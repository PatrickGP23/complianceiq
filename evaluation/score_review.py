"""Un-blind the reviewer ratings and write results/baseline.json.

Usage: python evaluation/score_review.py results/review_r1.csv results/review_r2.csv [--key results/review_key.json]
"""
import argparse
import csv
import json
import os
import statistics

ap = argparse.ArgumentParser()
ap.add_argument("sheets", nargs="+")
ap.add_argument("--key", default="results/review_key.json")
ap.add_argument("--out", default="results/baseline.json")
a = ap.parse_args()
key = json.load(open(a.key))
scores = {"rag": [], "tfidf": []}
per_reviewer = []
for path in a.sheets:
    mine = {"rag": [], "tfidf": []}
    for row in csv.DictReader(open(path, newline="", encoding="utf-8")):
        for slot in ("A", "B"):
            v = row.get(f"rating_{slot}_1to5", "").strip()
            if v:
                system = key[row["id"]][slot]
                scores[system].append(float(v))
                mine[system].append(float(v))
    per_reviewer.append({"sheet": os.path.basename(path), **{k: round(statistics.mean(v), 2) if v else None for k, v in mine.items()}})
res = {
    "rag_mean": round(statistics.mean(scores["rag"]), 2) if scores["rag"] else None,
    "tfidf_mean": round(statistics.mean(scores["tfidf"]), 2) if scores["tfidf"] else None,
    "ratings": {k: len(v) for k, v in scores.items()},
    "per_reviewer": per_reviewer,
}
res["rag_better"] = res["rag_mean"] is not None and res["tfidf_mean"] is not None and res["rag_mean"] > res["tfidf_mean"]
json.dump(res, open(a.out, "w"), indent=2)
print(json.dumps(res, indent=2))
