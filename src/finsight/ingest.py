"""Read a PDF page by page so each page can later be saved to the `pages` table.

Run it with:  uv run python -m finsight.ingest
"""

from pathlib import Path

from pypdf import PdfReader  # library that opens PDFs and pulls out their text

from finsight.db import connect  # opens a connection to our Neon database

# The PDFs live in data/raw/, which git ignores, so they are never committed
# (see the data policy in README.md).
# parents[2] = go up from src/finsight/ingest.py to the project root.
RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"

# Every press release we load: (file name, ticker, quarter, where it officially came from).
# To add a new quarter, add its files here and run this script again.
# Files already in the database are skipped, so running it twice is safe.
FILES = [
    # Q2 FY27 (quarter ended 30 September 2026)
    ("tcs_q2fy27_press_inr.pdf", "TCS", "Q2 FY27", "https://www.tcs.com"),
    ("infy_q2fy27_press_inr.pdf", "INFY", "Q2 FY27", "https://www.infosys.com/investors/reports-filings/quarterly-results/2026-2027/q2/documents/ifrs-inr-press-release.pdf"),
    ("wipro_q2fy27_press.pdf", "WIPRO", "Q2 FY27", "https://www.wipro.com/content/dam/nexus/en/investor/quarterly-results/2026-2027/q2fy27/press-release-q2fy27.pdf"),
    ("hcltech_q2fy27_investor_release.pdf", "HCLTECH", "Q2 FY27", "https://www.hcltech.com/sites/default/files/document/open/quarter-results/2026-10/hcltech-Q2-fy27-Investor-release.pdf"),
    ("techm_q2fy27_press.pdf", "TECHM", "Q2 FY27", "https://insights.techmahindra.com/investors/tml-q2-fy-27-press-release.pdf"),
    # Q1 FY27 (quarter ended 30 June 2026)
    ("tcs_q1fy27_press_inr.pdf", "TCS", "Q1 FY27", "https://www.tcs.com/investor-relations"),
    ("infy_q1fy27_press_inr.pdf", "INFY", "Q1 FY27", "https://www.infosys.com/investors/reports-filings/quarterly-results/2026-2027/q1.html"),
    ("wipro_q1fy27_press.pdf", "WIPRO", "Q1 FY27", "https://www.wipro.com/investors/quarterly-results/"),
    ("techm_q1fy27_press.pdf", "TECHM", "Q1 FY27", "https://insights.techmahindra.com/investors/tml-q1-fy-27-press-release.pdf"),
    ("hcltech_q1fy27_investor_release.pdf", "HCLTECH", "Q1 FY27", "https://www.hcltech.com/investors/results-reports"),
]


def extract_pages(pdf_path: Path) -> list[tuple[int, str]]:
    reader = PdfReader(pdf_path)
    result = []
    
    for number, page in enumerate(reader.pages, start=1):
        text = page.extract_text()
        result.append((number,text))
    return result

def save_document(pdf_path: Path, ticker: str, quarter: str, doc_type: str, source_url: str) -> int:
    """Save one PDF into the database: one row in `documents`, one row per page in `pages`.

    Returns the document's id. Safe to run twice: if this company already has
    this kind of document for this quarter, nothing is saved again.
    """
    # Read the PDF first (Sameer's function), so we don't hold a
    # database connection open while the slow PDF parsing happens.
    pages = extract_pages(pdf_path)

    # Everything inside this one "with" block is ONE transaction:
    # either all of it is saved, or (if anything fails) none of it is.
    # That way we can never end up with a document that has only half its pages.
    with connect() as conn:
        # 1. Find the company's id from its ticker, e.g. 'TCS' -> 1.
        #    %s is a placeholder that psycopg fills in safely.
        company_id = conn.execute(
            "SELECT id FROM companies WHERE ticker = %s", (ticker,)
        ).fetchone()[0]
        # (ticker,) with a comma is a tuple of one item; psycopg needs a tuple.

        # 2. Is this document already in the database? If so, stop here.
        existing = conn.execute(
            "SELECT id FROM documents WHERE company_id = %s AND quarter = %s AND doc_type = %s",
            (company_id, quarter, doc_type),
        ).fetchone()  # None if there is no such row
        if existing is not None:
            print(f"Already loaded as document {existing[0]}, skipping")
            return existing[0]

        # 3. Add the document row. RETURNING id hands back the id Postgres just created.
        document_id = conn.execute(
            "INSERT INTO documents (company_id, quarter, doc_type, source_url) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (company_id, quarter, doc_type, source_url),
        ).fetchone()[0]

        # 4. Add one row per page, linked to the document we just created.
        for page_number, text in pages:
            # Postgres can't store the invisible "NUL" character (\x00),
            # which PDFs sometimes contain, so we remove it first.
            clean_text = text.replace("\x00", "")
            conn.execute(
                "INSERT INTO pages (document_id, page_number, text) VALUES (%s, %s, %s)",
                (document_id, page_number, clean_text),
            )

    # Leaving the "with" block without an error commits (saves) everything.
    return document_id


# This block only runs when you start the file directly (python -m finsight.ingest),
# not when another file imports it. Handy for trying things out.
if __name__ == "__main__":
    for file_name, ticker, quarter, source_url in FILES:
        pdf_path = RAW_DIR / file_name
        if not pdf_path.exists():
            print(f"{ticker} {quarter}: {file_name} not found in data/raw, skipping")
            continue

        print(f"{ticker} {quarter}: ", end="")
        document_id = save_document(pdf_path, ticker, quarter, "press_release", source_url)

        # Double-check by asking the database how many pages it now has for this document.
        with connect() as conn:
            page_count = conn.execute(
                "SELECT count(*) FROM pages WHERE document_id = %s", (document_id,)
            ).fetchone()[0]
        print(f"document {document_id}, {page_count} pages in the database")
