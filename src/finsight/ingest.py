"""Read a PDF page by page so each page can later be saved to the `pages` table.

Run it with:  uv run python -m finsight.ingest
"""

from pathlib import Path

from pypdf import PdfReader  # library that opens PDFs and pulls out their text

from finsight.db import connect  # opens a connection to our Neon database

# The TCS Q2 FY27 press release. It lives in data/raw/, which git ignores,
# so the PDF itself is never committed (see the data policy in README.md).
# parents[2] = go up from src/finsight/ingest.py to the project root.
TCS_PDF = Path(__file__).resolve().parents[2] / "data" / "raw" / "tcs_q2fy27_press_inr.pdf"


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
    document_id = save_document(
        TCS_PDF,
        ticker="TCS",
        quarter="Q2 FY27",
        doc_type="press_release",
        # Only the TCS homepage is recorded in the old manifest; we'll store the
        # exact PDF link once we have it.
        source_url="https://www.tcs.com",
    )
    print(f"Document id: {document_id}")

    # Double-check by asking the database how many pages it now has for this document.
    with connect() as conn:
        page_count = conn.execute(
            "SELECT count(*) FROM pages WHERE document_id = %s", (document_id,)
        ).fetchone()[0]
    print(f"Pages stored in the database: {page_count}")
