"""Keyword baseline (task T5.4) and blind review sheet.

The baseline answers each gold-set question with the single most similar chunk by TF-IDF, i.e. what a
keyword search box would show. It is compared with the RAG answers saved by run_ragas.py
(results/answers.jsonl). Two reviewers rate both answers on a 1-5 scale without knowing which system
produced which (A/B order is randomised; the key is stored separately).

Usage:
  python evaluation/tfidf_baseline.py --index data/index --answers results/answers.jsonl
  -> results/review_sheet.csv (give to reviewers) and results/review_key.json (keep hidden)
Then:
  python evaluation/score_review.py results/review_sheet_reviewer1.csv results/review_sheet_reviewer2.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default="data/index")
    ap.add_argument("--answers", default="results/answers.jsonl")
    ap.add_argument("--out-dir", default="results")
    ap.add_argument("--seed", type=int, default=602)
    a = ap.parse_args()
    chunks = [json.loads(l) for l in open(os.path.join(a.index, "chunks.jsonl"), encoding="utf-8")]
    rows = [json.loads(l) for l in open(a.answers, encoding="utf-8")]
    rows = [r for r in rows if r["type"] == "in_scope"]
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
    mat = vec.fit_transform([c["text"] for c in chunks])
    rng = random.Random(a.seed)
    key, sheet = {}, []
    for r in rows:
        sims = linear_kernel(vec.transform([r["question"]]), mat).ravel()
        best = chunks[int(sims.argmax())]
        baseline = f"{best['text']} (Source: {best['source']}, {best['section']})"
        pair = [("rag", r["answer"]), ("tfidf", baseline)]
        rng.shuffle(pair)
        key[r["id"]] = {"A": pair[0][0], "B": pair[1][0]}
        sheet.append({"id": r["id"], "question": r["question"], "reference_answer": r["reference_answer"],
                      "answer_A": pair[0][1], "answer_B": pair[1][1], "rating_A_1to5": "", "rating_B_1to5": ""})
    os.makedirs(a.out_dir, exist_ok=True)
    with open(os.path.join(a.out_dir, "review_sheet.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(sheet[0]))
        w.writeheader()
        w.writerows(sheet)
    json.dump(key, open(os.path.join(a.out_dir, "review_key.json"), "w"), indent=2)
    print(f"{len(sheet)} questions -> review_sheet.csv (key in review_key.json; do not share with reviewers)")


if __name__ == "__main__":
    main()
