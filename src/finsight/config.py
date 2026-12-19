from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    finsight_env: str = "local"
    requests_per_minute: int = 20
    database_url: str
