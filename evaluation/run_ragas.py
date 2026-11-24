"""RAGAS evaluation of the deployed service (G2 / M6).

1. Sends every gold-set question to the live API with include_contexts=true.
2. Scores faithfulness, answer relevancy, context precision and context recall with RAGAS.
3. Scores out-of-scope handling: unanswerable questions should come back with in_scope = false.
4. Writes results/ragas_results.json (overall, per domain, per question) and results/answers.jsonl.

RAGAS needs a judge LLM and an embedding model. Choose one with --judge:
  openai   OPENAI_API_KEY set; judge gpt-4o-mini (cheapest reliable option, a few dollars for 100 questions)
  bedrock  AWS credentials; judge via Amazon Bedrock (set --judge-model)
  ollama   a local Ollama server (free, slow)
State the judge in the report: RAGAS scores depend on it.

Usage:
  python evaluation/run_ragas.py --url http://<alb-dns> --gold evaluation/gold_set.csv --judge openai
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import statistics
import time

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.guard import is_refusal  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "..", "results")
METRICS = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]


def load_gold(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if not r["id"].startswith("EXAMPLE")]
    return rows


def collect(url: str, rows: list[dict], api_key: str, timeout: float, path: str) -> list[dict]:
    """Query the API for each gold question, appending every answer to `path` as soon as it arrives.

    A rerun skips questions already in the file, so an interrupted laptop run resumes where it stopped. A request
    that fails is recorded with an error and retried on the next run instead of aborting the whole collection.
    """
    headers = {"x-api-key": api_key} if api_key else {}
    done = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            if not r.get("error"):
                done[r["id"]] = r
    todo = [r for r in rows if r["id"] not in done]
    print(f"{len(done)} answers already collected, {len(todo)} to go")
    with httpx.Client(timeout=timeout) as c, open(path, "a", encoding="utf-8") as f:
        for i, r in enumerate(todo, 1):
            t0 = time.perf_counter()
            try:
                resp = c.post(url.rstrip("/") + "/query", json={"question": r["question"], "include_contexts": True},
                              headers=headers)
                resp.raise_for_status()
                b = resp.json()
                rec = {**r, "answer": b["answer"], "contexts": b.get("contexts") or [], "in_scope_pred": b["in_scope"],
                       "latency_s": round(time.perf_counter() - t0, 2)}
                done[r["id"]] = rec
            except httpx.HTTPError as exc:
                rec = {**r, "error": type(exc).__name__, "latency_s": round(time.perf_counter() - t0, 2)}
            f.write(json.dumps(rec) + "\n")
            f.flush()
            print(f"[{len(done)}/{len(rows)}] {rec['latency_s']}s  {r['id']}{'  ' + rec['error'] if 'error' in rec else ''}",
                  flush=True)
    missing = [r["id"] for r in rows if r["id"] not in done]
    if missing:
        raise SystemExit(f"{len(missing)} questions failed ({', '.join(missing[:8])}...). Run the same command again "
                         "to retry only those; answers already collected are kept.")
    return [done[r["id"]] for r in rows]


def make_judge(kind: str, model: str | None):
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.llms import LangchainLLMWrapper

    if kind == "openai":
        from langchain_openai import ChatOpenAI, OpenAIEmbeddings

        return (LangchainLLMWrapper(ChatOpenAI(model=model or "gpt-4o-mini", temperature=0)),
                LangchainEmbeddingsWrapper(OpenAIEmbeddings(model="text-embedding-3-small")))
    if kind == "bedrock":
        from langchain_aws import BedrockEmbeddings, ChatBedrockConverse

        return (LangchainLLMWrapper(ChatBedrockConverse(model=model or "anthropic.claude-3-haiku-20240307-v1:0", temperature=0)),
                LangchainEmbeddingsWrapper(BedrockEmbeddings(model_id="amazon.titan-embed-text-v2:0")))
    if kind == "ollama":
        from langchain_ollama import ChatOllama, OllamaEmbeddings

        return (LangchainLLMWrapper(ChatOllama(model=model or "llama3.1:8b", temperature=0)),
                LangchainEmbeddingsWrapper(OllamaEmbeddings(model="nomic-embed-text")))
    raise SystemExit(f"Unknown judge {kind}")


def score(rows: list[dict], judge: str, judge_model: str | None) -> list[dict]:
    from ragas import EvaluationDataset, evaluate
    from ragas.metrics import Faithfulness, LLMContextPrecisionWithReference, LLMContextRecall, ResponseRelevancy

    llm, emb = make_judge(judge, judge_model)
    answerable = [r for r in rows if r["type"] == "in_scope" and r["in_scope_pred"]]
    ds = EvaluationDataset.from_list([{"user_input": r["question"], "response": r["answer"],
                                       "retrieved_contexts": r["contexts"], "reference": r["reference_answer"]}
                                      for r in answerable])
    res = evaluate(ds, metrics=[Faithfulness(), ResponseRelevancy(), LLMContextPrecisionWithReference(), LLMContextRecall()],
                   llm=llm, embeddings=emb)
    df = res.to_pandas()
    rename = {"faithfulness": "faithfulness", "answer_relevancy": "answer_relevancy",
              "llm_context_precision_with_reference": "context_precision", "context_recall": "context_recall"}
    for r, (_, row) in zip(answerable, df.iterrows()):
        for k, v in rename.items():
            if k in row:
                r[v] = None if row[k] != row[k] else round(float(row[k]), 4)  # NaN -> None
    return rows


def summarise(rows: list[dict], judge: str, judge_model: str | None) -> dict:
    def mean(vals):
        vals = [v for v in vals if v is not None]
        return round(statistics.mean(vals), 3) if vals else None

    def block(rs):
        return {"questions": len(rs), **{m: mean([r.get(m) for r in rs]) for m in METRICS}}

    ins = [r for r in rows if r["type"] == "in_scope"]
    oos = [r for r in rows if r["type"] == "out_of_scope"]
    domains = sorted({r["domain"] for r in ins})
    return {
        "judge": f"{judge}:{judge_model or 'default'}",
        "total_questions": len(rows),
        "overall": block(ins),
        "by_domain": {d: block([r for r in ins if r["domain"] == d]) for d in domains},
        "answered_rate_in_scope_pct": round(100 * sum(r["in_scope_pred"] for r in ins) / len(ins), 1) if ins else None,
        "out_of_scope": {"questions": len(oos),
                         "correctly_refused": sum((not r["in_scope_pred"]) or is_refusal(r["answer"]) for r in oos),
                         "refused_by_api_flag": sum(not r["in_scope_pred"] for r in oos),
                         "note": "correctly_refused counts the API flag or an answer whose first sentence declines"},
        "in_scope_declined_in_text": sum(is_refusal(r["answer"]) for r in ins),
        "targets": {"faithfulness": 0.85, "answer_relevancy": 0.80},
        "g2_met": None,
        "mean_latency_s": mean([r["latency_s"] for r in rows]),
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--gold", default=os.path.join(HERE, "gold_set.csv"))
    ap.add_argument("--judge", default="openai", choices=["openai", "bedrock", "ollama"])
    ap.add_argument("--judge-model")
    ap.add_argument("--api-key", default=os.environ.get("CIQ_API_KEY", ""))
    ap.add_argument("--timeout", type=float, default=900)
    ap.add_argument("--answers", help="reuse a saved answers.jsonl instead of querying the API")
    a = ap.parse_args()
    os.makedirs(RESULTS, exist_ok=True)
    if a.answers:
        rows = [json.loads(l) for l in open(a.answers)]
    else:
        rows = collect(a.url, load_gold(a.gold), a.api_key, a.timeout, os.path.join(RESULTS, "answers.jsonl"))
    rows = score(rows, a.judge, a.judge_model)
    summary = summarise(rows, a.judge, a.judge_model)
    o = summary["overall"]
    summary["g2_met"] = (o["faithfulness"] or 0) >= 0.85 and (o["answer_relevancy"] or 0) >= 0.80
    json.dump({"summary": summary, "questions": rows}, open(os.path.join(RESULTS, "ragas_results.json"), "w"), indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
