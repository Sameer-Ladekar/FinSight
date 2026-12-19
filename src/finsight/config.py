from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All of FinSight's settings in one place.

    Each field is read from an environment variable with the same name
    (case doesn't matter), or from the .env file. Values are type-checked:
    for example, REQUESTS_PER_MINUTE=abc fails with a clear error.
    """

    # Tell pydantic-settings to also read the .env file.
    model_config = SettingsConfigDict(env_file=".env")

    finsight_env: str = "local"     # which environment we're in (local, dev, prod)
    requests_per_minute: int = 20   # rate limit for questions
    database_url: str               # no default: FinSight can't start without it
