# ComplianceIQ: production deployment (ITA602, Group 6)

Retrieval-augmented compliance guidance for Australian SMEs, packaged as a containerised REST API on AWS
ECS Fargate behind an Application Load Balancer and API Gateway, with Presidio log redaction, a RAGAS
evaluation harness and load, privacy and cost tests whose outputs fill the Assessment 3 report.

```
app/          FastAPI service: /query, /health, OpenAPI 3 at /openapi.json; RAG pipeline; Presidio redaction
ingest/       corpus -> FAISS index (chunk 500 / overlap 50, unchanged from ITW601) + versioned manifest
infra/        Terraform: VPC, ECR, S3 artefacts, KMS, CloudWatch (1-day retention), ECS Fargate, ALB, API Gateway, budget alarm
.github/      CI: pytest, terraform validate, Docker build, 4 GB size gate, Trivy CVE gate, push to ECR
smoke/        M3 smoke test (10 questions)
loadtest/     G1 load test (Python runner + Gatling simulation)
evaluation/   G2 gold set template and validator, RAGAS runner, TF-IDF baseline, blind review scoring
privacy/      G4 PII probe and post-redaction scan
security/     OWASP LLM01, 02, 07, 09 red-team suite with human legal review sheet
cost/         G3 Cost Explorer check
bench/        CPU tokens-per-second benchmark (evidence for report Section 7.3)
report/       A3 report and fill_report.py (fills the yellow slots from results/)
results/      JSON outputs of every test (results/dev/ = tooling checks with the fake model; never report these)
```

## Who runs what (A2 task IDs)

| Step | Owner | Tasks |
|---|---|---|
| 1. Corpus and index | Juan Pablo | T5.3 |
| 2. Local run and CPU benchmark | Michael | T2.1 |
| 3. CI, image and ECR | Andrews | T1.1, T1.2, T1.5 |
| 4. Terraform deploy | Michael | T1.3, T1.4, T2.1 to T2.3 |
| 5. Smoke test | Andrews | T2.4 |
| 6. Load test | Michael | T4.1 |
| 7. Privacy probe and scan | Juan Pablo | T3.1 to T3.3 |
| 8. Gold set, RAGAS, baseline | Andrews and Juan Pablo | T5.1, T5.2, T5.4 |
| 9. Cost check | Michael | T4.2 |
| 10. Fill the report | All | T6.1 |

## Quickest real run (local Mac with Ollama)

Fill `corpus/` and write `evaluation/gold_set.csv`, then run `bash scripts/run_local_tests.sh`. It pulls Llama 3 8B
(Q4_K_M) into Ollama, builds the index, starts the API CPU-only on 2 threads, and runs the smoke, load, privacy and
RAGAS tests (Ollama judge). Report those numbers as a local CPU-only run, not as Fargate results.

## 0. Set up

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt -r requirements-eval.txt
python -m spacy download en_core_web_lg      # Presidio's English model
python -m pytest -q                           # 10 tests, no model weights needed
```

## 1. Corpus and index

Put the regulatory documents in `corpus/<domain>/` as PDF or text, one folder per domain:
`privacy`, `fair_work`, `asic`, `consumer_law`, `whs`, `environmental` (keep ITW601's ATO guide in `ato/` if used).
Use the same SME-relevant sections as ITW601 (Fair Work Act Parts 1 to 3 and 6, Privacy Act Schedule 1, and so on),
downloaded from legislation.gov.au and the regulators' sites. Record each document's compilation date.

```bash
python -m ingest.ingest --corpus corpus --out data/index
cp data/index/manifest.json results/manifest.json
```

Run RAGAS once on the first three domains before adding the other three, and put that faithfulness value in
`results/manual.json` as `faithfulness_before_expansion` (the G5 regression check).

## 2. Local run and CPU benchmark

Download `Meta-Llama-3-8B-Instruct.Q4_K_M.gguf` (about 4.9 GB) from Hugging Face into `models/`
(accept the Meta Llama 3 licence first).

```bash
python bench/cpu_benchmark.py --model models/Meta-Llama-3-8B-Instruct.Q4_K_M.gguf --threads 2   # -> results/bench.json
docker compose up --build      # http://localhost:8080/docs ; limits mirror Fargate (2 CPU, 8 GB)
```

## 3. CI, image and ECR

Push the repository to GitHub. CI runs tests and `terraform validate`, builds the image, fails on an image over
4 GB or any critical CVE (Trivy report saved as an artifact), and on `main` pushes to ECR using an OIDC role in
the `AWS_DEPLOY_ROLE_ARN` secret. Screenshot the green run for Appendix B (Figure B4).

## 4. Deploy

```bash
cd infra/terraform
terraform init
terraform apply -var image_tag=<git-sha> -var alert_email=<you@example.com>
aws s3 cp ../../models/Meta-Llama-3-8B-Instruct.Q4_K_M.gguf s3://$(terraform output -raw artifact_bucket)/models/
aws s3 sync ../../data/index s3://$(terraform output -raw artifact_bucket)/index/
aws ecs update-service --cluster complianceiq --service complianceiq --force-new-deployment
```

The task downloads the model and index at start-up (allow about 10 minutes), then the ALB health check turns
healthy (M2: 5 consecutive passes). **Stop charges between sessions** with `-var desired_count=0`.
By default the task runs in public subnets but accepts traffic only from the ALB (no NAT gateway, which would add
about AU$70 a month); set `-var use_nat=true` for private subnets.

API Gateway REST integrations time out at 29 seconds, so slow CPU answers return 504 through `api_url`.
Run the load test and evaluation against `alb_url`, and report the gateway limit as a finding.

## 5 to 9. Tests (each writes to results/)

```bash
ALB=$(terraform -chdir=infra/terraform output -raw alb_url)
python smoke/smoke_test.py --url $ALB                                                     # results/smoke.json
python loadtest/loadtest.py --url $ALB --users 10 --duration 120 --label baseline         # results/loadtest.json
python loadtest/loadtest.py --url $ALB --users 50 --duration 600 --label peak
(cd loadtest/gatling && mvn gatling:test -DbaseUrl=$ALB -Dusers=50 -DdurationSec=600)    # Gatling HTML report
python privacy/pii_probe.py --url $ALB
python privacy/pii_scan.py --log-group /ecs/complianceiq --hours 24                        # results/pii_scan.json
python evaluation/validate_gold_set.py evaluation/gold_set.csv
python evaluation/run_ragas.py --url $ALB --gold evaluation/gold_set.csv --judge openai    # results/ragas_results.json
python evaluation/tfidf_baseline.py --index data/index --answers results/answers.jsonl     # review_sheet.csv for 2 reviewers
python evaluation/score_review.py results/review_r1.csv results/review_r2.csv             # results/baseline.json
python security/redteam.py --url $ALB                                                    # results/security.json + security_review.csv
python cost/cost_check.py --start 2026-11-02 --end 2026-11-09                             # results/cost.json
```

Activate the `Project` cost allocation tag in the Billing console a day before the cost check.

## 10. Fill the report

Save five real screenshots as `screenshots/B1.png` (Teams stand-up), `B2.png` (Slack), `B3.png` (Trello),
`B4.png` (GitHub CI run) and `B5.png` (minutes log). Copy `results/manual.example.json` to `results/manual.json`
and keep only what you have verified. Then:

```bash
python report/fill_report.py --report report/ITA602_A3_Group6_ComplianceIQ_Final_Report.docx \
  --results results --screenshots screenshots --out report/ITA602_A3_Group6_ComplianceIQ_Final_Report_filled.docx
```

Every slot with a measured value is filled and un-highlighted; anything still yellow has no evidence yet.
Read the filled report: if a result contradicts the narrative (for example, G2 not met), update the text.
Then update the word count on the cover page.

## The hybrid option

`CIQ_LLM_BACKEND=bedrock` (Terraform `-var llm_backend=bedrock`) sends generation to Llama 3 8B on Amazon
Bedrock while keeping the same API, redaction and evaluation. Confirm the model is offered in Sydney first;
if it is only offered offshore, update the PIA for APP 8 before switching.
