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