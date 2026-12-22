# 1. Start from a small Linux that already has Python 3.12
FROM python:3.12-slim

# 2. Get the uv tool into the box
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# 3. Make and enter the /app folder
WORKDIR /app

# 4. Install packages first (Docker caches this step, so code changes rebuild fast)
#    README.md is needed too, because pyproject.toml points to it.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# 5. Copy our code and finish installing
COPY src ./src
RUN uv sync --frozen --no-dev

# 6. Download the embedding model now, while building, so the server
#    doesn't have to download ~100 MB every time it starts.
ENV FASTEMBED_CACHE=/app/models
RUN uv run --no-sync python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/app/models')"

# 7. Start the API. 0.0.0.0 = accept visitors from outside the box; Cloud Run uses port 8080
#    --no-sync = don't re-check the packages at start-up, they're already installed.
CMD ["uv", "run", "--no-sync", "uvicorn", "finsight.api:app", "--host", "0.0.0.0", "--port", "8080"]
