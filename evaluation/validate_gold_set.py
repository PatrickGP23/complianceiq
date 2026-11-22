"""Check the gold set before running RAGAS: 100 questions (30 Privacy, 30 Fair Work, 30 ASIC, 10 out of scope),
every reference answer written by one member and verified by a different member.

Usage: python evaluation/validate_gold_set.py evaluation/gold_set.csv
"""
import collections
import csv
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "evaluation/gold_set.csv"
rows = [r for r in csv.DictReader(open(path, newline="", encoding="utf-8")) if not r["id"].startswith("EXAMPLE")]
problems = []
if len(rows) != 100:
    problems.append(f"expected 100 questions, found {len(rows)}")
ids = [r["id"] for r in rows]
if len(ids) != len(set(ids)):
    problems.append("duplicate ids")
for r in rows:
    if r["type"] not in ("in_scope", "out_of_scope"):
        problems.append(f"{r['id']}: type must be in_scope or out_of_scope")
    if not r["verified_by"].strip():
        problems.append(f"{r['id']}: reference answer not verified")
    if r["verified_by"].strip() == r["written_by"].strip():
        problems.append(f"{r['id']}: verifier must differ from author")
    if "[" in r["question"] or "[" in r["reference_answer"]:
        problems.append(f"{r['id']}: template text left in place")
dom = collections.Counter(r["domain"] for r in rows if r["type"] == "in_scope")
# Agreed composition (A2 feedback point 5): 30 in-scope questions per evaluation domain + 10 out-of-scope
EXPECTED = {"privacy": 30, "fair_work": 30, "asic": 30}
for d, n in EXPECTED.items():
    if dom.get(d, 0) != n:
        problems.append(f"domain {d}: expected {n} in-scope questions, found {dom.get(d, 0)}")
oos = sum(r["type"] == "out_of_scope" for r in rows)
if oos != 10:
    problems.append(f"expected 10 out-of-scope questions, found {oos}")
print("In-scope questions by domain:", dict(dom))
print("Out-of-scope questions:", sum(r["type"] == "out_of_scope" for r in rows))
if problems:
    print("\nProblems:\n- " + "\n- ".join(problems[:30]))
    sys.exit(1)
agree = [r.get("verifier_agrees", "").strip().lower() for r in rows]
if all(agree):
    po = sum(x == "yes" for x in agree) / len(agree)
    print(f"Verifier agreement on first pass: {po:.0%} (disagreements must be resolved by the third member)")
print("Gold set OK")
