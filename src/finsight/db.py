import psycopg

from finsight.config import Settings


def database_version() -> str:
    settings = Settings()
    with psycopg.connect(settings.database_url) as conn:
        row = conn.execute("SELECT version()").fetchone()
    return row[0]
