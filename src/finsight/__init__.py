from finsight.config import Settings
from finsight.db import database_version


def main() -> None:
    settings = Settings()
    print(f"FinSight is starting in the {settings.finsight_env} environment")
    print(f"Rate limit: {settings.requests_per_minute} questions per minute")
    print(f"Connected to: {database_version()}")
