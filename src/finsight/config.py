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
    # Rate limits for questions (see ratelimit.py).
    visitor_questions_per_10_min: int = 10    # logged out: per internet address (IP)
    user_questions_per_10_min: int = 30       # logged in: per email
    daily_question_cap: int = 300             # everyone together, per 24 hours (protects the free AI quota)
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

    # Login: the website (Next.js) signs a short "pass" (a JWT) with this secret, and the API checks it
    # with the same secret. Both sides must have the SAME value. Optional: without it, nobody is logged in
    # and FinSight works exactly as before (chats stay in the browser).
    auth_api_secret: SecretStr | None = None

    # MCP over the internet (the /mcp address on the API): AI apps must send this key as
    #   Authorization: Bearer <MCP_API_KEY>
    # Optional: without it, /mcp is switched off (the local "stdio" MCP server works without a key).
    mcp_api_key: SecretStr | None = None

    # The API's public address. MCP answers use it for links to our own copies of the filings
    # (the website doesn't need it: it already knows where the API is).
    public_api_url: str = "https://finsight-api-f5adli3wya-el.a.run.app"


def parse_origins(text):
    # The ALLOWED_ORIGINS setting -> a list of websites, e.g.
    #   "https://a.vercel.app/, http://localhost:3000" -> ["https://a.vercel.app", "http://localhost:3000"]
    # Spaces and a trailing "/" are removed (browsers send neither), and empty parts are skipped.
    return [origin.strip().rstrip("/") for origin in text.split(",") if origin.strip()]
