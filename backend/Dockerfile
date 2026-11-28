# ---- base: dependencies + baked-in embedding model --------------------------------------
FROM python:3.12-slim AS base
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 HF_HOME=/opt/hf

# CPU-only torch: the default wheel bundles CUDA (~2 GB) that we can't use anyway
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install -r requirements.txt
# Bake the embedding model into the image: containers start fast and never need the internet
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-small-en-v1.5')"

# ---- test: same image + dev deps + tests (docker build --target test .) ------------------
FROM base AS test
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY app ./app
COPY tests ./tests
COPY pytest.ini .
ENV HF_HUB_OFFLINE=1
CMD ["pytest", "-q"]

# ---- runtime: what actually ships ---------------------------------------------------------
FROM base AS runtime
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin app && mkdir /data && chown app /data
COPY app ./app
COPY scripts ./scripts
ENV HF_HUB_OFFLINE=1 RAG_DATA_DIR=/data RAG_ENV=prod
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=5 \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"
# ONE worker: Chroma's local store and our in-process limiter/ingest queue are single-process by design.
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "1", "--no-access-log", "--timeout-keep-alive", "75"]
