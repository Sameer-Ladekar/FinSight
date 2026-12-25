from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All of FinSight's settings in one place.

    Each field is read from an environment variable with the same name
    (case doesn't matter), or from the .env file. Values are type-checked:
    for example, REQUESTS_PER_MINUTE=abc fails with a clear error.
    """

    # Tell pydantic-settings to also read the .env file.
    # extra="ignore": .env also holds settings for other tools (like LANGSMITH_*),
    # which aren't fields here - skip them instead of failing.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    finsight_env: str = "local"     # which environment we're in (local, dev, prod)
    requests_per_minute: int = 20   # rate limit for questions
    database_url: str               # no default: FinSight can't start without it

    # SecretStr hides the key: printing it shows '**********' instead of the real
    # value, so it can't leak into logs or error messages by accident.
    # To use the real key, call settings.google_api_key.get_secret_value().
    google_api_key: SecretStr
    llm_model: str = "gemini-3.8-flash"  # which Gemini model answers questions

    # Groq = the backup AI, used only when Gemini is busy. Optional: with no key, we just keep retrying Gemini.
    groq_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-120b"   # a smaller option on Groq: "openai/gpt-oss-20b"

    # Which websites may call this API from the browser (CORS), separated by commas.
    # Locally that's the Next.js dev server; on Cloud Run, add the Vercel address, e.g.
    #   ALLOWED_ORIGINS=https://finsight.vercel.app,http://localhost:3000
    allowed_origins: str = "http://localhost:3000"
