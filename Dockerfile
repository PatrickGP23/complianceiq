# syntax=docker/dockerfile:1.7
# Multi-stage build (milestone M1). Model weights and the FAISS index are NOT baked into the image:
# they are downloaded from S3 at start-up (scripts/entrypoint.sh), which keeps the image under 4 GB
# and lets the corpus be updated without rebuilding the image.

FROM python:3.11-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake git \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY requirements.txt .
# CPU build of llama-cpp-python with OpenBLAS-free defaults; wheels go to /wheels
RUN pip wheel --wheel-dir /wheels -r requirements.txt
# Pre-fetch the embedding model so the runtime never calls Hugging Face
RUN pip install /wheels/* && python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2', cache_folder='/hf')" \
    && python -m spacy download en_core_web_lg

FROM python:3.11-slim AS runtime
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 SENTENCE_TRANSFORMERS_HOME=/hf HF_HUB_OFFLINE=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 curl unzip \
    && rm -rf /var/lib/apt/lists/* \
    && curl -sSL "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o /tmp/aws.zip \
    && unzip -q /tmp/aws.zip -d /tmp && /tmp/aws/install && rm -rf /tmp/aws /tmp/aws.zip \
    && useradd --create-home --uid 10001 app
COPY --from=builder /wheels /wheels
RUN pip install /wheels/* && rm -rf /wheels
COPY --from=builder /usr/local/lib/python3.11/site-packages/en_core_web_lg /usr/local/lib/python3.11/site-packages/en_core_web_lg
COPY --from=builder --chown=app:app /hf /hf
WORKDIR /srv
COPY --chown=app:app app ./app
COPY --chown=app:app ingest ./ingest
COPY --chown=app:app scripts/entrypoint.sh ./entrypoint.sh
RUN mkdir -p /models /data && chown app:app /models /data && chmod +x entrypoint.sh
USER app
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=180s CMD curl -fsS http://localhost:8080/health || exit 1
ENTRYPOINT ["./entrypoint.sh"]
