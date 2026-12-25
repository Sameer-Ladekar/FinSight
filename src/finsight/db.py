"""Everything that talks to the FinSight Postgres database (hosted on Neon)."""

from pathlib import Path

import psycopg  # the library that lets Python talk to Postgres

from finsight.config import Settings

# Path to schema.sql, which sits in the same folder as this file.
SCHEMA_FILE = Path(__file__).parent / "schema.sql"

# The 5 companies in the MVP, as (ticker, full name, sector).
COMPANIES = [
    ("TCS", "Tata Consultancy Services", "IT Services"),
    ("INFY", "Infosys", "IT Services"),
    ("WIPRO", "Wipro", "IT Services"),
    ("HCLTECH", "HCL Technologies", "IT Services"),
    ("TECHM", "Tech Mahindra", "IT Services"),
]


def connect() -> psycopg.Connection:
    """Open a new connection to the database, using DATABASE_URL from .env."""
    return psycopg.connect(Settings().database_url)


def database_version() -> str:
    """Ask Postgres which version it is. A quick way to prove the connection works."""
    # "with" closes the connection automatically when the block ends.
    with connect() as conn:
        row = conn.execute("SELECT version()").fetchone()  # fetchone() = first row
    return row[0]  # the row is a tuple; the version text is its first item


def create_tables() -> None:
    """Run schema.sql. Safe to call every time, thanks to IF NOT EXISTS."""
    with connect() as conn:
        conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
    # Leaving the "with" block without an error commits (saves) the changes.


def seed_companies() -> None:
    """Insert the 5 companies. Ones already there are skipped, so no duplicates."""
    with connect() as conn:
        for ticker, name, sector in COMPANIES:
            conn.execute(
                # %s are placeholders: psycopg fills them in safely,
                # which protects against SQL injection.
                "INSERT INTO companies (ticker, name, sector) VALUES (%s, %s, %s) "
                # If this ticker already exists, do nothing instead of failing.
                "ON CONFLICT (ticker) DO NOTHING",
                (ticker, name, sector),
            )


def list_companies() -> list[tuple]:
    """Return every company as (id, ticker, name), in id order."""
    with connect() as conn:
        return conn.execute("SELECT id, ticker, name FROM companies ORDER BY id").fetchall()


def run_migration(path: str) -> None:
    """Run one migration file (e.g. migrations/001_users_chats.sql) against the database."""
    sql = Path(path).read_text(encoding="utf-8")
    with connect() as conn:
        conn.execute(sql)
    print(f"Ran {path}")


if __name__ == "__main__":
    # uv run python -m finsight.db migrate migrations/001_users_chats.sql
    import sys

    if len(sys.argv) == 3 and sys.argv[1] == "migrate":
        run_migration(sys.argv[2])
    else:
        print("Usage: uv run python -m finsight.db migrate <file.sql>")
