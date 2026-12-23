"""
    uv run python -m finsight.vision

Some PDF pages are pictures (e.g. Tech Mahindra's P&L table on page 7), so pypdf
gets almost no text from them. For those pages we take a picture of the page,
ask Gemini to read it, and add what it reads to the page's text in the database.
"""

import time
from pathlib import Path

import httpx2   # the library Gemini uses for internet calls; we catch its network errors
import pypdfium2
from google import genai
from google.genai import errors, types

from finsight.config import Settings
from finsight.db import connect
from finsight.ingest import FILES

RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"

# Which PDF file belongs to which company and quarter, e.g. ("TCS", "Q1 FY27") -> "tcs_q1fy27_press_inr.pdf".
# We reuse the list from ingest.py, so there's only one place to add new files.
PDF_FILES = {(ticker, quarter): file_name for file_name, ticker, quarter, url in FILES}

# A page with less text than this is probably a picture.
MIN_CHARACTERS = 300

# The prompt for Gemini, written by Sameer.
VISION_PROMPT = """This image is a page from a company's financial report.
Rules:
1. Output every table as a Markdown table, with all text extracted properly.
2. Copy numbers exactly as they appear. Do not round or calculate.
3. Keep the column headers clear (e.g. which quarter each column is), and keep the units (₹ crore, INR Mn, %).
4. If a number is unclear, write [unclear]. Never guess.
5. Don't add anything that is not in the image. Output only the table, no explanation.
6. If the page has no table, output only: NO TABLE"""


def find_image_pages():
    # Pages that have almost no text, with the company they belong to.
    sql = """
        SELECT pages.id, companies.ticker, documents.quarter, pages.page_number, pages.text
        FROM pages
        JOIN documents ON documents.id = pages.document_id
        JOIN companies ON companies.id = documents.company_id
        WHERE length(pages.text) < %s AND pages.source = 'text'
        ORDER BY companies.ticker, pages.page_number
    """
    with connect() as conn:
        return conn.execute(sql, (MIN_CHARACTERS,)).fetchall()


def page_to_png(pdf_path, page_number):
    # Take a picture of one page. scale=2 makes it sharp enough to read small digits.
    pdf = pypdfium2.PdfDocument(pdf_path)
    page = pdf[page_number - 1]          # pypdfium2 counts pages from 0
    image = page.render(scale=2).to_pil()
    png_path = RAW_DIR / "page_images" / f"{pdf_path.stem}_p{page_number}.png"
    png_path.parent.mkdir(exist_ok=True)
    image.save(png_path)
    return png_path


def read_image(png_path):
    # Send the picture + our prompt to Gemini and get back its text.
    settings = Settings()
    # timeout: give up after 2 minutes (in milliseconds) instead of waiting forever on a stuck connection.
    # Reading a picture is slower than answering text, so it gets more time than graph.py's 60 seconds.
    client = genai.Client(
        api_key=settings.google_api_key.get_secret_value(),
        http_options=types.HttpOptions(timeout=120_000),
    )
    picture = types.Part.from_bytes(data=png_path.read_bytes(), mime_type="image/png")

    # Gemini is sometimes overloaded (503) or too slow (timeout), so try up to 3 times, waiting a bit in between.
    for attempt in range(3):
        try:
            response = client.models.generate_content(model=settings.llm_model, contents=[picture, VISION_PROMPT])
            return response.text.strip()
        except (errors.ServerError, httpx2.TransportError):   # overloaded, timed out, or connection dropped
            if attempt == 2:
                raise
            print("  Gemini is busy, trying again in 20 seconds...")
            time.sleep(20)


if __name__ == "__main__":
    if VISION_PROMPT.startswith("PLACEHOLDER"):
        raise SystemExit("Write VISION_PROMPT first (see the TODO in vision.py).")

    for page_id, ticker, quarter, page_number, old_text in find_image_pages():
        pdf_path = RAW_DIR / PDF_FILES[(ticker, quarter)]
        png_path = page_to_png(pdf_path, page_number)
        new_text = read_image(png_path)

        # No table on this page (e.g. a cover page): add nothing, but still mark it
        # as 'vision' so we don't send it to Gemini again next time.
        if new_text == "NO TABLE":
            new_text = ""

        # Keep the old text and add what Gemini read. source='vision' marks it as read from a picture.
        with connect() as conn:
            conn.execute(
                "UPDATE pages SET text = %s, source = 'vision' WHERE id = %s",
                ((old_text + "\n" + new_text) if new_text else old_text, page_id),
            )
        print(f"{ticker} {quarter} page {page_number}: added {len(new_text)} characters (picture saved to {png_path.name})")
