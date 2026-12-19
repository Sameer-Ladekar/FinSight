from finsight.config import Settings
from finsight.db import create_tables, database_version, list_companies, seed_companies


def main() -> None:
    settings = Settings()
    print(f"FinSight is starting in the {settings.finsight_env} environment")
    print(f"Connected to: {database_version()}")
    create_tables()
    seed_companies()
    print("Companies in the database:")
    for company_id, ticker, name in list_companies():
        print(f"  {company_id}  {ticker:<8} {name}")
