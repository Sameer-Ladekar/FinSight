-- FinSight database schema. Safe to run many times (IF NOT EXISTS).

CREATE TABLE IF NOT EXISTS companies (
    id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ticker  TEXT NOT NULL UNIQUE,
    name    TEXT NOT NULL,
    sector  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    company_id  BIGINT NOT NULL REFERENCES companies(id),
    quarter     TEXT NOT NULL,
    doc_type    TEXT NOT NULL,
    source_url  TEXT NOT NULL,
    fetched_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
