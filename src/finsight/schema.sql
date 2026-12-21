-- FinSight database schema. Safe to run many times (IF NOT EXISTS).
-- IF NOT EXISTS = only create the table if it isn't there yet,
-- so running this again never wipes or duplicates anything.

-- One row per company we cover (TCS, Infosys, ...).
CREATE TABLE IF NOT EXISTS companies (
    -- id: a number Postgres assigns automatically (1, 2, 3, ...).
    -- PRIMARY KEY = this column uniquely identifies each row.
    id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- ticker: the stock symbol, e.g. 'TCS'. UNIQUE = no two rows can share one.
    ticker  TEXT NOT NULL UNIQUE,
    -- NOT NULL = this column must always have a value.
    name    TEXT NOT NULL,
    sector  TEXT NOT NULL
);

-- One row per source document (e.g. a quarterly press release PDF).
CREATE TABLE IF NOT EXISTS documents (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- Which company this document belongs to.
    -- REFERENCES = it must match an id in the companies table (a "foreign key").
    company_id  BIGINT NOT NULL REFERENCES companies(id),
    quarter     TEXT NOT NULL,   -- e.g. 'Q2 FY27'
    doc_type    TEXT NOT NULL,   -- e.g. 'press_release'
    source_url  TEXT NOT NULL,   -- where we downloaded it from, so every number can be traced back
    -- When we fetched it. DEFAULT now() fills in the current time automatically.
    fetched_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row = one page of one document, so answers can cite "page 2".
CREATE TABLE IF NOT EXISTS pages (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,  -- auto-numbered ID
    document_id  BIGINT NOT NULL REFERENCES documents(id),         -- which PDF this page came from
    page_number  INTEGER NOT NULL,                                 -- 1, 2, 3, ...
    text         TEXT NOT NULL,                                    -- the words on that page
    UNIQUE (document_id, page_number)                              -- a page can't be stored twice
);

-- Where a page's text came from: 'text' = read straight from the PDF,
-- 'vision' = Gemini read it from a picture of the page (could misread a digit).
ALTER TABLE pages ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'text';

-- pgvector: lets Postgres store embeddings and find the closest ones.
CREATE EXTENSION IF NOT EXISTS vector;

-- One row = one small piece ("chunk") of a page, with its embedding.
-- An embedding is a list of 384 numbers that captures what the text MEANS,
-- so "sales" and "revenue" end up close together even though the words differ.
CREATE TABLE IF NOT EXISTS chunks (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    page_id       BIGINT NOT NULL REFERENCES pages(id),   -- which page this piece came from
    chunk_number  INTEGER NOT NULL,                       -- 1, 2, 3, ... within that page
    text          TEXT NOT NULL,                          -- the piece of text itself
    embedding     vector(384) NOT NULL,                   -- its meaning, as 384 numbers
    UNIQUE (page_id, chunk_number)                        -- a piece can't be stored twice
);