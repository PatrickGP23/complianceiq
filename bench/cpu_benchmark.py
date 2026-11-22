"""Measure real CPU inference speed for Llama 3 8B Q4_K_M (evidence for report Section 7.3).

Run with --threads 2 to mirror the 2 vCPU Fargate task. Uses realistic prompts: the system prompt plus five
retrieved chunks from the built index, so prompt length matches production.
Writes results/bench.json with prompt-processing and generation tokens per second and end-to-end latency.

Usage:
  python bench/cpu_benchmark.py --model models/Meta-Llama-3-8B-Instruct.Q4_K_M.gguf --index data/index --threads 2 --runs 5
Note: an Apple-silicon Mac is several times faster per thread than a Fargate vCPU, so treat laptop numbers as a
lower bound on Fargate latency and say so in the report. The Fargate load test remains the primary evidence.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

QUESTIONS = [
    "Do I have to pay casual employees a loading on their hourly rate?",
    "What are my obligations if a customer asks to access their personal data?",
    "When do I have to notify the OAIC about a data breach?",
    "How much annual leave are full-time employees entitled to?",
    "What records must an employer keep for employees?",
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--index", default="data/index")
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--max-tokens", type=int, default=200)
    ap.add_argument("--embedding-backend", default="sentence_transformers")
    ap.add_argument("--out", default="results/bench.json")
    a = ap.parse_args()

    from llama_cpp import Llama

    from app.embeddings import make_embedder
    from app.llm import build_prompt
    from app.rag import Index

    idx = Index.load(a.index)
    emb = make_embedder(a.embedding_backend, "sentence-transformers/all-MiniLM-L6-v2")
    t = time.perf_counter()
    llm = Llama(model_path=a.model, n_ctx=4096, n_threads=a.threads, n_gpu_layers=0, verbose=False)
    load_s = time.perf_counter() - t
    runs = []
    for q in QUESTIONS[: a.runs]:
        hits = idx.search(emb.embed([q])[0], 5)
        prompt = build_prompt(q, "\n\n".join(f"[{c.source}, {c.section}] {c.text}" for c, _ in hits))
        n_prompt = len(llm.tokenize(prompt.encode()))
        t0 = time.perf_counter()
        first = None
        n_out = 0
        for _ in llm(prompt, max_tokens=a.max_tokens, temperature=0.1, stop=["<|eot_id|>"], stream=True):
            if first is None:
                first = time.perf_counter()
            n_out += 1
        end = time.perf_counter()
        runs.append({"question": q, "prompt_tokens": n_prompt, "completion_tokens": n_out,
                     "time_to_first_token_s": round(first - t0, 2), "total_s": round(end - t0, 2),
                     "prompt_tps": round(n_prompt / (first - t0), 2),
                     "gen_tps": round((n_out - 1) / (end - first), 2) if n_out > 1 else None})
        print(json.dumps(runs[-1]))
    med = lambda k: round(statistics.median(r[k] for r in runs if r[k] is not None), 2)
    res = {"model": os.path.basename(a.model), "threads": a.threads, "machine": platform.platform(),
           "processor": platform.processor() or platform.machine(), "model_load_s": round(load_s, 1),
           "median_prompt_tps": med("prompt_tps"), "median_gen_tps": med("gen_tps"),
           "median_total_s": med("total_s"), "median_prompt_tokens": med("prompt_tokens"),
           "median_completion_tokens": med("completion_tokens"), "runs": runs,
           "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(res, open(a.out, "w"), indent=2)
    print(json.dumps({k: v for k, v in res.items() if k != "runs"}, indent=2))


if __name__ == "__main__":
    main()
