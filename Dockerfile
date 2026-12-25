# The FinSight API in a box, for Google Cloud Run.
# The port comes from $PORT (Cloud Run sets it to 8080); if it isn't set, 8080 is used.

# 1. Start from a small Linux that already has Python 3.12
FROM python:3.12-slim

# 2. Get the uv tool into the box
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# 3. Run as a normal user (ID 1000), not as "root": safer, because the app can't change the system.
#    Every file and cache folder belongs to this user, so it can be written to at runtime.
#    (Their home folder /home/user is where the caches go.)
#    We also make the app folder now and give it to the user: otherwise WORKDIR (below) creates it as "root",
#    and installing the packages into it fails with "permission denied".
RUN useradd -m -u 1000 user && mkdir -p /home/user/app && chown user:user /home/user/app
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH
WORKDIR $HOME/app

# 4. Install packages first (Docker caches this step, so code changes rebuild fast)
#    README.md is needed too, because pyproject.toml points to it.
#    --chown=user: the copied files belong to our user, not to root.
COPY --chown=user pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# 5. Copy our code and finish installing
COPY --chown=user src ./src
RUN uv sync --frozen --no-dev

# 6. Download the AI models now, while building, so the server doesn't download them on every start:
#    the embedding model (~100 MB) and the reranker (~80 MB). They go in a folder our user owns.
ENV FASTEMBED_CACHE=/home/user/app/models
RUN uv run --no-sync python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/home/user/app/models')"
RUN uv run --no-sync python -c "from fastembed.rerank.cross_encoder import TextCrossEncoder; TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2', cache_dir='/home/user/app/models')"

# 7. The 5 filing PDFs the API serves at /filings/<name> (their official address isn't a direct PDF link).
#    Listed one by one, so the build stops with an error if one is missing.
COPY --chown=user data/raw/tcs_q1fy27_press_inr.pdf \
     data/raw/tcs_q2fy27_press_inr.pdf \
     data/raw/infy_q1fy27_press_inr.pdf \
     data/raw/wipro_q1fy27_press.pdf \
     data/raw/hcltech_q1fy27_investor_release.pdf \
     ./data/raw/

# 8. Start the API. 0.0.0.0 = accept visitors from outside the box.
#    Cloud Run tells the app which port to use in $PORT (8080).
#    --no-sync = don't re-check the packages at start-up, they're already installed.
EXPOSE 8080
CMD ["sh", "-c", "uv run --no-sync uvicorn finsight.api:app --host 0.0.0.0 --port ${PORT:-8080}"]
