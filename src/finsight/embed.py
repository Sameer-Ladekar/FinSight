"""
    uv run python -m finsight.embed

Splits every page into small pieces ("chunks"), turns each piece into an
embedding (384 numbers that capture its meaning) and saves them in the chunks table.
The embedding model runs on this laptop: free, private, no rate limits.
"""

import os    # to read the FASTEMBED_CACHE setting
import time

from fastembed import TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder
from langsmith import traceable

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


@traceable(run_type="retriever", name="semantic_search")   # shows up in LangSmith with its inputs and results
def semantic_search(question, tickers, limit=3, quarter=None):
    # Find the chunks whose MEANING is closest to the question, only for these companies
    # (and only this quarter, if one is given, e.g. "Q1 FY27").
    # Returns a list of (ticker, quarter, page_number, chunk_text, distance), closest first.
    question_vector = to_vector(next(model.embed([QUERY_PREFIX + question])))
    sql = """
        SELECT companies.ticker, documents.quarter, pages.page_number, chunks.text,
               chunks.embedding <=> %s::vector AS distance      -- <=> = cosine distance (smaller = closer)
        FROM chunks
        JOIN pages ON pages.id = chunks.page_id
        JOIN documents ON documents.id = pages.document_id
        JOIN companies ON companies.id = documents.company_id
        WHERE companies.ticker = ANY(%s)
          AND (%s::text IS NULL OR documents.quarter = %s)     -- no quarter given = all quarters
          -- skip tiny chunks (like an almost-empty cover page): count only the text
          -- AFTER the "[TICKER QUARTER, page N]" label line
          AND length(chunks.text) - position(E'\n' in chunks.text) >= %s
        ORDER BY distance
        LIMIT %s
    """
    with connect() as conn:
        return conn.execute(sql, (question_vector, tickers, quarter, quarter, MIN_CHUNK_LENGTH, limit)).fetchall()


# ---------------------------------------------------------------------------
# Reranker: a second, more careful look at the pages search found.
#
# Search (keyword + meaning) is fast but rough: it turns the question and each page into
# numbers SEPARATELY and compares them. A "cross-encoder" reads the question and one page
# TOGETHER and gives a score for "how well does this page answer this question?".
# That is slower, so we only use it on a handful of pages search already found.
# ---------------------------------------------------------------------------
RERANK_MODEL_NAME = "Xenova/ms-marco-MiniLM-L-6-v2"   # small, ~80 MB, runs on this laptop
# How many characters of each page the reranker reads. It can only take ~512 word pieces
# (roughly 2,000 characters) anyway. We tried 1,000 (faster, ~0.7 s less per company),
# but it picked the right page first less often (MRR 0.83 vs 0.87), so we keep 2,000.
RERANK_CHARS = 2000
reranker = TextCrossEncoder(RERANK_MODEL_NAME, cache_dir=os.environ.get("FASTEMBED_CACHE"))


def rerank(question, pages, keep=3):
    """
    pages: a list of pages whose LAST item is the page text,
           e.g. (ticker, quarter, page_number, text) from search.
    Returns the `keep` pages the cross-encoder thinks answer the question best, best first.
    """
    # page[-1] = the last item = the text. Only show the model the start of each page.
    texts = [page[-1][:RERANK_CHARS] for page in pages]
    scores = list(reranker.rerank(question, texts))   # one score per page: higher = better match

    # Pair each score with its page: [(score, (ticker, quarter, page_number, text)), ...]
    scored = list(zip(scores, pages))

    # Sort so the highest score comes first (each item is (score, page), so sort by item[0]).
    scored.sort(key=lambda item: item[0], reverse=True)

    # Keep only the best `keep` pages, and drop the scores.
    return [page for score, page in scored[:keep]]


if __name__ == "__main__":
    create_tables()
    start = time.perf_counter()
    count = embed_all_pages()
    print(f"Embedded {count} chunks in {time.perf_counter() - start:.1f}s")
