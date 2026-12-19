from finsight.config import Settings
from finsight.db import create_tables, database_version, list_companies, seed_companies


def main() -> None:
    """Entry point: this is what runs when you type `uv run finsight`."""
    settings = Settings()  # load settings from .env (and environment variables)
    print(f"FinSight is starting in the {settings.finsight_env} environment")
    print(f"Connected to: {database_version()}")

    create_tables()   # make sure the tables exist
    seed_companies()  # make sure the 5 companies are in them

    print("Companies in the database:")
    for company_id, ticker, name in list_companies():
        # {ticker:<8} pads the ticker to 8 characters so the names line up.
        print(f"  {company_id}  {ticker:<8} {name}")
