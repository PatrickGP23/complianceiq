"""Build evaluation/gold_set_verification.xlsx: one row per draft question with the exact source text beside it.

The verifier reads the source excerpt, then marks each reference answer yes or no in column H and, for a "no",
writes the corrected answer in column I. evaluation/import_verification.py turns the completed sheet into
evaluation/gold_set.csv.

Usage: python evaluation/make_verification_sheet.py <excerpts.json> [--out evaluation/gold_set_verification.xlsx]
"""
from __future__ import annotations

import argparse
import json

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

HEAD = ["ID", "Domain", "Type", "Question", "Reference answer (AI draft)", "Source section",
        "Exact text from the indexed source", "Correct? (yes / no)", "If no: corrected answer", "Notes"]
WIDTHS = [8, 10, 11, 36, 48, 22, 70, 12, 40, 24]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("excerpts")
    ap.add_argument("--out", default="evaluation/gold_set_verification.xlsx")
    a = ap.parse_args()
    rows = json.load(open(a.excerpts, encoding="utf-8"))

    wb = Workbook()
    info = wb.active
    info.title = "How to verify"
    lines = [
        "Gold-set verification (ITA602 Assessment 3, Group 6)",
        "",
        "Each row is one draft question with a reference answer drafted by AI from the indexed documents.",
        "Column G shows the exact text of the cited section, taken from the same PDFs the system indexes.",
        "",
        "For every row:",
        "1. Read the question and the reference answer (columns D and E).",
        "2. Read the source text (column G). If it is cut short, open the PDF in corpus/ at the cited section.",
        "3. In column H choose yes if the answer is correct and complete enough to grade against, otherwise no.",
        "4. For a no, write the corrected answer in column I, based only on the source text.",
        "5. Out-of-scope rows (OOS-01 to OOS-10): answer yes if the topic really is outside the indexed documents.",
        "",
        "When every row has yes or no, save the file and run:",
        "    python evaluation/import_verification.py --verifier \"Your name\"",
        "That writes evaluation/gold_set.csv, which the RAGAS run uses.",
    ]
    for i, t in enumerate(lines, 1):
        info.cell(row=i, column=1, value=t).font = Font(bold=(i == 1), size=14 if i == 1 else 11)
    info.column_dimensions["A"].width = 110

    ws = wb.create_sheet("Questions")
    ws.append(HEAD)
    for c, w in zip(ws[1], WIDTHS):
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3B5C")
        c.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[c.column_letter].width = w
    for r in rows:
        ws.append([r["id"], r["domain"], r["type"], r["question"], r["reference_answer"], r["source_section"],
                   r.get("excerpt") or "Out of scope: no source text. Check the topic is not covered by the indexed documents.",
                   "", "", ""])
    yellow = PatternFill("solid", fgColor="FFF2CC")
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
        row[7].fill = yellow
        row[8].fill = yellow
        ws.row_dimensions[row[0].row].height = 150
    dv = DataValidation(type="list", formula1='"yes,no"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"H2:H{ws.max_row}")
    ws.freeze_panes = "E2"
    ws.auto_filter.ref = f"A1:J{ws.max_row}"
    wb.active = 1
    wb.save(a.out)
    print(f"wrote {a.out} with {len(rows)} questions")


if __name__ == "__main__":
    main()
