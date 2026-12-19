"""Read a PDF page by page so each page can later be saved to the `pages` table.

Run it with:  uv run python -m finsight.ingest
"""

from pathlib import Path

from pypdf import PdfReader  # library that opens PDFs and pulls out their text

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

   


# This block only runs when you start the file directly (python -m finsight.ingest),
# not when another file imports it. Handy for trying things out.
if __name__ == "__main__":
    pages = extract_pages(TCS_PDF)
    print(f"{TCS_PDF.name}: {len(pages)} pages")
    for page_number, text in pages:
        # Show the first 80 characters of each page, on one line.
        preview = " ".join(text.split())[:80]
        print(f"  page {page_number}: {preview}")
