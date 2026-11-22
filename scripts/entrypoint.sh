#!/usr/bin/env sh
# Fetch model weights and the FAISS index from S3 when running on AWS, then start the API.
# Locally (docker compose) the files are mounted, so the downloads are skipped.
set -eu

MODEL_FILE="${CIQ_MODEL_PATH:-/models/Meta-Llama-3-8B-Instruct.Q4_K_M.gguf}"
INDEX_DIR="${CIQ_INDEX_DIR:-/data/index}"

if [ -n "${CIQ_ARTIFACT_BUCKET:-}" ]; then
  if [ "${CIQ_LLM_BACKEND:-llama_cpp}" = "llama_cpp" ] && [ ! -f "$MODEL_FILE" ]; then
    echo "Downloading model from s3://$CIQ_ARTIFACT_BUCKET/models/"
    aws s3 cp "s3://$CIQ_ARTIFACT_BUCKET/models/$(basename "$MODEL_FILE")" "$MODEL_FILE" --only-show-errors
  fi
  if [ ! -f "$INDEX_DIR/index.faiss" ]; then
    echo "Downloading index from s3://$CIQ_ARTIFACT_BUCKET/index/"
    aws s3 sync "s3://$CIQ_ARTIFACT_BUCKET/index/" "$INDEX_DIR" --only-show-errors
  fi
fi

exec uvicorn app.main:app --host 0.0.0.0 --port 8080 --workers 1 --timeout-keep-alive 120
