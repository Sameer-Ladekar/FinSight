from pathlib import Path

import psycopg

from finsight.config import Settings

SCHEMA_FILE = Path(__file__).parent / "schema.sql"

COMPANIES = [
    ("TCS", "Tata Consultancy Services", "IT Services"),
    ("INFY", "Infosys", "IT Services"),
    ("WIPRO", "Wipro", "IT Services"),
    ("HCLTECH", "HCL Technologies", "IT Services"),
    ("TECHM", "Tech Mahindra", "IT Services"),
]


def connect() -> psycopg.Connection:
    return psycopg.connect(Settings().database_url)


def database_version() -> str:
    with connect() as conn:
        row = conn.execute("SELECT version()").fetchone()
    return row[0]


def create_tables() -> None:
    with connect() as conn:
        conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))


def seed_companies() -> None:
    with connect() as conn:
        for ticker, name, sector in COMPANIES:
            conn.execute(
                "INSERT INTO companies (ticker, name, sector) VALUES (%s, %s, %s) "
                "ON CONFLICT (ticker) DO NOTHING",
                (ticker, name, sector),
            )


def list_companies() -> list[tuple]:
    with connect() as conn:
        return conn.execute("SELECT id, ticker, name FROM companies ORDER BY id").fetchall()
