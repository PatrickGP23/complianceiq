"""Turn the completed verification workbook into evaluation/gold_set.csv.

Every row must be marked yes or no. A "no" must carry a corrected answer, which replaces the AI draft; such rows
are recorded with verifier_agrees = no so the first-pass agreement rate stays honest. The verifier's name goes in
verified_by; written_by keeps the AI-draft label, so the validator's author-differs-from-verifier rule holds.

Usage: python evaluation/import_verification.py --verifier "Michael" [--sheet evaluation/gold_set_verification.xlsx]
"""
from __future__ import annotations

import argparse
import csv
import sys

from openpyxl import load_workbook


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verifier", required=True)
    ap.add_argument("--sheet", default="evaluation/gold_set_verification.xlsx")
    ap.add_argument("--draft", default="evaluation/gold_set_draft.csv")
    ap.add_argument("--out", default="evaluation/gold_set.csv")
    a = ap.parse_args()

    marks = {}
    ws = load_workbook(a.sheet, data_only=True)["Questions"]
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[0]:
            continue
        verdict = (row[7] or "").strip().lower()
        marks[row[0]] = (verdict, (row[8] or "").strip(), (row[9] or "").strip())

    rows = list(csv.DictReader(open(a.draft, newline="", encoding="utf-8")))
    problems, corrected = [], 0
    for r in rows:
        verdict, fix, _ = marks.get(r["id"], ("", "", ""))
        if verdict not in ("yes", "no"):
            problems.append(f"{r['id']}: column H must be yes or no")
            continue
        if verdict == "no":
            if not fix:
                problems.append(f"{r['id']}: marked no but column I (corrected answer) is empty")
                continue
            r["reference_answer"] = fix
            corrected += 1
        r["verified_by"] = a.verifier
        r["verifier_agrees"] = verdict
    if problems:
        print("Not written. Fix these rows first:\n- " + "\n- ".join(problems[:40]))
        sys.exit(1)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {a.out}: {len(rows)} questions, {len(rows) - corrected} accepted as drafted, {corrected} corrected")


if __name__ == "__main__":
    main()
