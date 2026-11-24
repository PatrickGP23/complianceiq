#!/usr/bin/env bash
# One-command local test run on a Mac (or Linux) with Ollama installed.
# Produces REAL measurements in results/ from a CPU-only, 2-thread run that approximates the Fargate task.
# Prerequisites: corpus/<domain>/ filled with the regulatory documents; evaluation/gold_set.csv written and verified.
# Usage: bash scripts/run_local_tests.sh
set -euo pipefail
export PYTHONUNBUFFERED=1   # show progress live in the terminal and run_log.txt
cd "$(dirname "$0")/.."
MODEL="${CIQ_OLLAMA_MODEL:-llama3:8b-instruct-q4_K_M}"
JUDGE="${RAGAS_JUDGE_MODEL:-llama3.1:8b}"

command -v ollama >/dev/null || { echo "Ollama is not installed. Install it from ollama.com, open it once, then run this again."; exit 1; }
FREE_GB=$(df -g . | awk 'NR==2{print $4}' 2>/dev/null || echo 99)
NEED_GB=3   # model already downloaded; the first run also needs about 5 GB for it
[ -f "$HOME/.ollama/models/manifests/registry.ollama.ai/library/${MODEL%%:*}/${MODEL#*:}" ] || NEED_GB=10
if [ "${FREE_GB:-99}" -lt "$NEED_GB" ]; then echo "Only ${FREE_GB} GB free; this run needs about ${NEED_GB} GB. Free some space first."; exit 1; fi
mkdir -p results
MODE="${1:-full}"   # full | --security-only (smoke + red team, about 40 min) | --ragas-only
if [ "$MODE" = "--security-only" ]; then
  # keep the first run's results for the before/after comparison in the report
  [ -f results/security.json ] && [ ! -f results/security_before_guard.json ] && cp results/security.json results/security_before_guard.json
  [ -f results/smoke.json ] && [ ! -f results/smoke_before_guard.json ] && cp results/smoke.json results/smoke_before_guard.json
  rm -f results/smoke.json results/security.json results/security_review.csv
elif [ "$MODE" != "--ragas-only" ]; then
  rm -f results/smoke.json results/loadtest.json results/security.json results/security_review.csv results/pii_scan.json results/query_events.jsonl
fi
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
# Only touch the network when something is missing, so a rerun works offline.
REQ_HASH=$(cat requirements-dev.txt requirements-eval.txt | shasum | cut -c1-12)
if [ "$(cat .venv/.req_hash 2>/dev/null)" != "$REQ_HASH" ]; then
  pip install -q -r requirements-dev.txt -r requirements-eval.txt presidio-analyzer presidio-anonymizer sentence-transformers
  echo "$REQ_HASH" > .venv/.req_hash
else
  echo "Python packages already installed"
fi
python -c "import en_core_web_lg" 2>/dev/null || python -m spacy download en_core_web_lg -q || true
if [ -f "$HOME/.ollama/models/manifests/registry.ollama.ai/library/${MODEL%%:*}/${MODEL#*:}" ]; then
  echo "Model $MODEL already downloaded"
else
  ollama pull "$MODEL"
fi

echo "== 1. Index =="
python -m ingest.ingest --corpus corpus --out data/index
cp data/index/manifest.json results/manifest.json

echo "== 2. Start API (CPU only, 2 threads) =="
# A server left over from an interrupted run would answer instead of this one and double the memory used.
for pid in $(lsof -ti tcp:8080 -sTCP:LISTEN 2>/dev/null); do
  if ps -p "$pid" -o command= | grep -q "app.main:app"; then echo "Stopping leftover ComplianceIQ server (pid $pid)"; kill "$pid"; fi
done
sleep 2
if lsof -ti tcp:8080 -sTCP:LISTEN >/dev/null 2>&1; then echo "Port 8080 is used by another program. Close it and run again."; exit 1; fi
# Unload the model so Ollama starts with an empty prompt cache.
curl -s localhost:11434/api/generate -d "{\"model\": \"$MODEL\", \"keep_alive\": 0}" >/dev/null || true
# 8 GB laptops: a 2,048-token context fits five 500-character chunks plus a 256-token answer, and mlock keeps the
# weights in RAM so generation is not slowed to a crawl by paging.
CIQ_LLM_BACKEND=ollama CIQ_OLLAMA_MODEL="$MODEL" CIQ_N_THREADS=2 CIQ_INDEX_DIR=data/index \
  CIQ_N_CTX="${CIQ_N_CTX:-2048}" CIQ_OLLAMA_MLOCK="${CIQ_OLLAMA_MLOCK:-1}" \
  uvicorn app.main:app --port 8080 > results/api_local.log 2>&1 &
API_PID=$!
trap 'kill $API_PID 2>/dev/null || true' EXIT INT TERM
until curl -fsS localhost:8080/health >/dev/null 2>&1; do
  kill -0 $API_PID 2>/dev/null || { echo "The API failed to start; see results/api_local.log"; exit 1; }
  sleep 3
done
curl -s localhost:8080/health; echo
echo "Warming up the model (first answer loads it into memory)..."
curl -s -m 900 localhost:8080/query -H 'content-type: application/json' -d '{"question": "What is personal information?"}' >/dev/null || true

URL=http://localhost:8080
if [ "$MODE" = "--security-only" ]; then
echo "== 3. Smoke test (regression check) =="; python smoke/smoke_test.py --url $URL || true
echo "== 5. Security (20 tests) ==";           python security/redteam.py --url $URL || true
echo
echo "Done. Before: results/security_before_guard.json   After: results/security.json"
exit 0
fi
if [ "$MODE" != "--ragas-only" ]; then
# Order matters on a laptop: the single-request model would leave the load tests' timed-out requests queued on the
# server, so the accuracy-sensitive tests run first on an idle server and the load tests run last.
echo "== 3. Smoke test ==";   python smoke/smoke_test.py --url $URL || true
echo "== 4. Privacy probe ==";python privacy/pii_probe.py --url $URL --repeat 2
echo "== 5. Security ==";     python security/redteam.py --url $URL || true
echo "== 6. Load test ==";    python loadtest/loadtest.py --url $URL --users 10 --duration 300 --label baseline
                              python loadtest/loadtest.py --url $URL --users 50 --duration 600 --label peak
echo "== 7. PII scan of every stored log line =="
                              grep '"event": "query"' results/api_local.log > results/query_events.jsonl || true
                              python privacy/pii_scan.py --file results/query_events.jsonl
fi
if [ -f evaluation/gold_set.csv ] && python evaluation/validate_gold_set.py evaluation/gold_set.csv; then
  echo "== 8. RAGAS =="
  if [ -n "${OPENAI_API_KEY:-}" ]; then
    # Answers come from the local model; only the scoring of those answers goes to the OpenAI judge.
    echo "Judge: OpenAI gpt-4o-mini (OPENAI_API_KEY is set)"
    python evaluation/run_ragas.py --url $URL --gold evaluation/gold_set.csv --judge openai --judge-model gpt-4o-mini
  else
    echo "Judge: local Ollama $JUDGE (slow on an 8 GB laptop; set OPENAI_API_KEY to use gpt-4o-mini)"
    ollama pull "$JUDGE"; ollama pull nomic-embed-text
    python evaluation/run_ragas.py --url $URL --gold evaluation/gold_set.csv --judge ollama --judge-model "$JUDGE"
  fi
  echo "== 9. Baseline sheet =="
  python evaluation/tfidf_baseline.py --index data/index --answers results/answers.jsonl
else
  echo "== 8-9. SKIPPED: evaluation/gold_set.csv is missing or not yet verified by a second team member."
  echo "   When it is ready, run:  bash scripts/run_local_tests.sh --ragas-only"
fi
echo
echo "Done. Real results are in results/. Next: two reviewers rate results/review_sheet.csv, then run"
echo "evaluation/score_review.py, add screenshots and results/manual.json, and run report/fill_report.py."
echo "Report these as a LOCAL CPU-only run (2 threads, Ollama, $(uname -m)), not as Fargate results."
