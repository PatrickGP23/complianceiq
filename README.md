# ComplianceIQ

Retrieval-augmented generation (RAG) assistant that answers plain-English compliance questions for Australian small and medium businesses, with every answer grounded in and cited to Australian regulatory documents. Served as a REST API, packaged with Docker, and set up for deployment on AWS with Terraform.

## The problem

Small business owners have to follow the Fair Work Act, the Privacy Act, ATO guidelines and ASIC guidance, but these documents run to thousands of pages and legal advice is expensive. A general chatbot can answer confidently and still be wrong. ComplianceIQ only answers from the loaded regulatory text, cites the section it used, refuses questions outside its scope, and always adds a disclaimer that it is not legal advice.

## How it works

1. **Ingest:** regulatory PDFs are split into chunks of 500 with an overlap of 50, embedded with `all-MiniLM-L6-v2`, and stored in a FAISS index with a versioned manifest.
2. **Retrieve and generate:** for each question the API retrieves the most relevant chunks and Llama 3 8B Instruct (4-bit GGUF, run with llama.cpp) writes an answer that cites its sources.
3. **Guardrails:** out-of-scope questions and prompt-injection attempts get a refusal. Microsoft Presidio redacts personal information before anything is logged.
4. **Serve:** FastAPI exposes `POST /query`, `GET /health` and an OpenAPI 3 spec.

## Tech stack

Python 3.11, FastAPI, llama-cpp-python, Llama 3 8B Instruct (Q4_K_M), sentence-transformers, FAISS, LangChain text splitters, Microsoft Presidio, Docker, Terraform, AWS (ECS Fargate, Application Load Balancer, API Gateway, ECR, S3, KMS, CloudWatch), GitHub Actions, Trivy, RAGAS, Gatling, pytest. An optional backend sends generation to Llama 3 on Amazon Bedrock with the same API.

## Results

- **Corpus:** 9,934 indexed chunks from the Fair Work Act 2009, the Privacy Act and ASIC regulatory guides.
- **Evaluation set:** 100 test questions (34 Fair Work, 34 ASIC, 32 Privacy), each with a reference answer and source section, scored with RAGAS. The repo also includes a blind two-reviewer comparison against a TF-IDF baseline.
- **Smoke test:** 10 out of 10 test questions returned a cited answer in a local CPU-only run.
- **Security:** 20 out of 20 automated red-team checks passed after adding guardrails, covering OWASP LLM risks LLM01 (prompt injection), LLM02 (sensitive information), LLM07 (system prompt leakage) and LLM09 (misinformation). Three answers on legal edge cases were flagged for human legal review.
- **Finding:** on CPU only, the model is too slow for many users at once. With 10 simultaneous users the median answer took about 4 minutes and 16% of requests timed out; with 50 users 93% timed out. The next step is GPU inference or the Bedrock backend.

## Run it locally

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt -r requirements-eval.txt
python -m spacy download en_core_web_lg
python -m pytest -q                      # unit tests, no model needed
```

Download `Meta-Llama-3-8B-Instruct.Q4_K_M.gguf` from Hugging Face into `models/` (accept the Meta Llama 3 licence first), put the regulatory documents in `corpus/<domain>/`, then:

```bash
python -m ingest.ingest --corpus corpus --out data/index
docker compose up --build                # API docs at http://localhost:8080/docs
```

```bash
curl -X POST http://localhost:8080/query \
     -H "Content-Type: application/json" \
     -d '{"question": "Do I have to pay casual employees a loading?"}'
```

The full deployment and test runbook (Terraform, load, privacy, RAGAS and cost tests) is in [docs/RUNBOOK.md](docs/RUNBOOK.md).

## Project structure

```
app/          FastAPI service, RAG pipeline, Presidio redaction
ingest/       documents to FAISS index, with a versioned manifest
infra/        Terraform for AWS
evaluation/   gold test set, RAGAS runner, TF-IDF baseline, blind review scoring
security/     OWASP LLM red-team suite
smoke/ loadtest/ privacy/ cost/ bench/   test and benchmark scripts
results/      JSON outputs of each test
```

## Team

Group 6 project for ITA602 (Master of Information Technology, Torrens University Australia), building on an earlier ITW601 prototype supervised by Dr. Renu Sabharwal.

- Michael Patrick Gomez Paucar: Technical Lead. Local run and CPU benchmark, Terraform deployment, load test, cost check.
- Juan Pablo Ramirez Otalvaro: corpus and index, privacy probe and scan, gold test set.
- Andrews Odoi Otchere: CI pipeline, Docker image and ECR, smoke test, gold test set and RAGAS.

ComplianceIQ gives general information only and is not legal advice.
