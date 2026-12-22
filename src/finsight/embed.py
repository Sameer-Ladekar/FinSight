"""
    uv run python -m finsight.embed

Splits every page into small pieces ("chunks"), turns each piece into an
embedding (384 numbers that capture its meaning) and saves them in the chunks table.
The embedding model runs on this laptop: free, private, no rate limits.
"""

import os    # to read the FASTEMBED_CACHE setting
import time

from fastembed import TextEmbedding

from finsight.db import connect, create_tables

MODEL_NAME = "BAAI/bge-small-en-v1.5"   # small English model, 384 numbers per text
CHUNK_SIZE = 800                        # about 800 characters per chunk
OVERLAP = 100                           # each chunk repeats the last ~100 characters of the one before
MIN_CHUNK_LENGTH = 100                  # chunks with less text than this (after the label) are skipped in search

# BGE models work better when the QUESTION (not the chunks) starts with this sentence.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

# Load the model once (the first time, it downloads ~100 MB).
# FASTEMBED_CACHE is set in the Docker image; on the laptop it's not set, so the default folder is used.
model = TextEmbedding(MODEL_NAME, cache_dir=os.environ.get("FASTEMBED_CACHE"))


def split_into_chunks(text):
    # Cut the text into pieces of about CHUNK_SIZE characters.
    # Where possible, cut at a line break so we don't split a line of a table in half.
    chunks = []
    start = 0
    while start < len(text):
        end = start + CHUNK_SIZE
        if end < len(text):
            line_break = text.rfind("\n", start + CHUNK_SIZE // 2, end)
            if line_break != -1:
                end = line_break
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = end - OVERLAP   # step back a little so nothing is lost at the cut
    return [chunk for chunk in chunks if chunk]


def to_vector(numbers):
    # Postgres wants a vector written like '[0.1,0.2,...]'
    return "[" + ",".join(str(float(n)) for n in numbers) + "]"


def embed_all_pages():
    sql = """
        SELECT pages.id, companies.ticker, documents.quarter, pages.page_number, pages.text
        FROM pages
        JOIN documents ON documents.id = pages.document_id
        JOIN companies ON companies.id = documents.company_id
        ORDER BY pages.id
    """
    with connect() as conn:
        pages = conn.execute(sql).fetchall()

    # Build every chunk first. Each one starts with its label, e.g. "[TCS Q2 FY27, page 1]",
    # so the embedding also knows which company and page it is about.
    rows = []
    for page_id, ticker, quarter, page_number, text in pages:
        for number, piece in enumerate(split_into_chunks(text), start=1):
            rows.append((page_id, number, f"[{ticker} {quarter}, page {page_number}]\n{piece}"))

    # Turn all chunks into embeddings in one go.
    embeddings = list(model.embed([text for page_id, number, text in rows]))

    # Save them. ON CONFLICT DO NOTHING = running this again won't add duplicates.
    with connect() as conn:
        for (page_id, number, text), embedding in zip(rows, embeddings):
            conn.execute(
                """INSERT INTO chunks (page_id, chunk_number, text, embedding)
                   VALUES (%s, %s, %s, %s::vector)
                   ON CONFLICT (page_id, chunk_number) DO NOTHING""",
                (page_id, number, text, to_vector(embedding)),
            )
    return len(rows)


def semantic_search(question, tickers, limit=3):
    # Find the chunks whose MEANING is closest to the question, only for these companies.
    question_vector = to_vector(next(model.embed([QUERY_PREFIX + question])))
    sql = """
        SELECT companies.ticker, pages.page_number, chunks.text,
               chunks.embedding <=> %s::vector AS distance      -- <=> = cosine distance (smaller = closer)
        FROM chunks
        JOIN pages ON pages.id = chunks.page_id
        JOIN documents ON documents.id = pages.document_id
        JOIN companies ON companies.id = documents.company_id
        WHERE companies.ticker = ANY(%s)
          -- skip tiny chunks (like an almost-empty cover page): count only the text
          -- AFTER the "[TICKER QUARTER, page N]" label line
          AND length(chunks.text) - position(E'\n' in chunks.text) >= %s
        ORDER BY distance
        LIMIT %s
    """
    with connect() as conn:
        return conn.execute(sql, (question_vector, tickers, MIN_CHUNK_LENGTH, limit)).fetchall()


if __name__ == "__main__":
    create_tables()
    start = time.perf_counter()
    count = embed_all_pages()
    print(f"Embedded {count} chunks in {time.perf_counter() - start:.1f}s")
