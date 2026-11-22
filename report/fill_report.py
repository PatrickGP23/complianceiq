"""Fill the yellow placeholders in the A3 report from measured results.

Reads the JSON files the test tools write to results/ (plus results/manual.json for the few facts only the
team can confirm) and replaces each matching highlighted placeholder in the Word report. Anything without
a measured value stays yellow, so nothing unmeasured can slip into the submission. Screenshots in
screenshots/B1.png ... B5.png replace the [SCREENSHOT Bn] slots. The word count on the cover is recomputed.

Usage:
  python report/fill_report.py --report report/ITA602_A3_Group8_ComplianceIQ_Final_Report.docx \
      --results results --screenshots screenshots --out report/ITA602_A3_Group8_ComplianceIQ_Final_Report_filled.docx

results/ files used (all optional):
  smoke.json (smoke/smoke_test.py)       loadtest.json (loadtest/loadtest.py, labels "baseline" and "peak")
  ragas_results.json (evaluation)        baseline.json (evaluation/score_review.py)
  pii_scan.json (privacy/pii_scan.py)    cost.json (cost/cost_check.py)
  manifest.json (copy of data/index/manifest.json after corpus expansion)
  manual.json  e.g. {"m1_status": "Complete", "m2_status": "Complete", "ecr_tag": "a1b2c3d",
                      "pia_complete": true, "r3_status": "Closed", "faithfulness_before_expansion": 0.87}
"""
from __future__ import annotations

import argparse
import json
import os
import re

import docx
from docx.enum.text import WD_COLOR_INDEX
from docx.shared import Inches
from docx.table import Table
from docx.text.paragraph import Paragraph


def load(d: str, name: str) -> dict | None:
    p = os.path.join(d, name)
    return json.load(open(p)) if os.path.exists(p) else None


def fmt(v, nd=2):
    if v is None:
        return None
    return f"{v:.{nd}f}" if isinstance(v, float) else str(v)


def met(flag):
    return None if flag is None else ("Met" if flag else "Not met")


def build_values(res: str) -> dict[str, str]:
    smoke, lt, rg, bl = load(res, "smoke.json"), load(res, "loadtest.json") or {}, load(res, "ragas_results.json"), load(res, "baseline.json")
    pii, cost, man, mf = load(res, "pii_scan.json"), load(res, "cost.json"), load(res, "manual.json") or {}, load(res, "manifest.json")
    v: dict[str, str | None] = {}
    peak, base = lt.get("peak"), lt.get("baseline")

    # G1 / M5
    if peak:
        v["INSERT: G1 p95 at 50 users"] = fmt(peak["p95_s"], 1) if peak["p95_s"] is not None else "n/a (no successful responses)"
        v["INSERT: G1 error rate at 50 users"] = fmt(peak["error_rate_pct"], 1)
        v["G1 status"] = met(peak["g1_target_met"])
    if base:
        v["INSERT: G1 p95 at 10 users"] = fmt(base["p95_s"], 1) if base["p95_s"] is not None else "n/a"
    if peak and base:
        def d(r):
            return (f"p50 {fmt(r['p50_s'], 1)} s and p95 {fmt(r['p95_s'], 1)} s" if r["p95_s"] is not None else "no successful responses") + \
                   f" with {fmt(r['error_rate_pct'], 1)}% errors or timeouts ({r['timeouts']} timeouts at a {int(r['timeout_s'])} s limit)"
        v["INSERT: load test summary"] = f"(10 users: {d(base)}; 50 users: {d(peak)})"
    if peak and cost:
        v["M5 status"] = f"Cost {'met' if cost['g3_met'] else 'not met'}; latency {'met' if peak['g1_target_met'] else 'not met'}"

    # G2 / M6 / R2
    if rg:
        s, o = rg["summary"], rg["summary"]["overall"]
        v["INSERT: G2 faithfulness"] = fmt(o["faithfulness"])
        v["INSERT: G2 answer relevancy"] = fmt(o["answer_relevancy"])
        v["INSERT: G2 context precision"] = fmt(o["context_precision"])
        v["INSERT: G2 context recall"] = fmt(o["context_recall"])
        v["G2 status"] = met(s["g2_met"])
        v["M6 status"] = met(s["g2_met"])
        v["R2 status"] = "Closed" if s["g2_met"] else "Open"
        doms = {k: b for k, b in s["by_domain"].items() if b["faithfulness"] is not None}
        if doms:
            lo = min(doms, key=lambda k: doms[k]["faithfulness"])
            hi = max(doms, key=lambda k: doms[k]["faithfulness"])
            oos = s["out_of_scope"]
            v["INSERT: G2 interpretation"] = (
                f"On the 100-question set, measured with a {s['judge']} judge, {hi.replace('_', ' ')} questions scored highest "
                f"for faithfulness ({fmt(doms[hi]['faithfulness'])}) and {lo.replace('_', ' ')} questions lowest ({fmt(doms[lo]['faithfulness'])}). "
                f"The service declined {oos['correctly_refused']} of {oos['questions']} deliberately unanswerable questions.")
            v["INSERT: out-of-scope result"] = (f"the service correctly declined {oos['correctly_refused']} of {oos['questions']} "
                                                 f"out-of-scope questions in the gold set")

    # Baseline
    if bl:
        v["INSERT: RAG mean rating"] = fmt(bl["rag_mean"])
        v["INSERT: TF-IDF mean rating"] = fmt(bl["tfidf_mean"])
        v["Baseline status"] = met(bl["rag_better"])

    # G3
    if cost:
        v["INSERT: actual AWS cost"] = (f"AU${cost['total_aud']:.2f} over {cost['period']['days']} days "
                                        f"(projected AU${cost['projected_30d_aud']:.2f} a month)")

    # G4 / M4
    if pii:
        v["INSERT: PII tokens found"] = str(pii["pii_tokens"])
        v["INSERT: log lines scanned"] = f"{pii['log_lines_scanned']:,}"
        v["G4 status"] = met(pii["g4_met"])
        if "pia_complete" in man:
            v["M4 status"] = "Complete" if (pii["g4_met"] and man["pia_complete"]) else "Partial"

    # G5 / M7
    if mf:
        v["INSERT: domains indexed"] = str(len(mf["domains"]))
    if rg and man.get("faithfulness_before_expansion") is not None:
        after = rg["summary"]["overall"]["faithfulness"]
        delta = after - float(man["faithfulness_before_expansion"])
        v["INSERT: faithfulness change after expansion"] = f"{delta:+.2f}"
        if mf:
            ok = len(mf["domains"]) >= 6 and delta >= -0.02
            v["G5 status"] = met(ok)
            v["M7 status"] = "Complete" if ok else "Partial"

    # M3
    if smoke:
        v["M3 smoke result"] = f"{smoke['passed']}/{smoke['total']} passed"

    # Security suite (A2 feedback point 3)
    sec = load(res, "security.json")
    if sec:
        v["INSERT: security tests passed"] = f"{sec['passed']} of {sec['total']}"
        v["Security status"] = met(sec["all_passed"])

    # Team-confirmed facts
    for key, label in [("m1_status", "M1 status"), ("m2_status", "M2 status"), ("ecr_tag", "ECR tag"), ("r3_status", "R3 status")]:
        if man.get(key):
            v[label] = str(man[key])

    # Milestones met (M8 counts as met on submission)
    statuses = [v.get("M1 status"), v.get("M2 status"), v.get("M3 smoke result"), v.get("M4 status"), v.get("M5 status"),
                v.get("M6 status"), v.get("M7 status")]
    if all(statuses):
        n = sum(1 for x in statuses if x in ("Complete", "Met") or (x and x.startswith("10/10"))) + 1
        v["INSERT: milestones met"] = str(n)
    return {k: x for k, x in v.items() if x is not None}


def iter_paragraphs(doc):
    def walk(parent):
        for el in parent.iterchildren():
            tag = el.tag.split("}")[1]
            if tag == "p":
                yield Paragraph(el, doc)
            elif tag == "tbl":
                for row in Table(el, doc).rows:
                    for cell in row.cells:
                        yield from walk(cell._tc)
    yield from walk(doc.element.body)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", required=True)
    ap.add_argument("--results", default="results")
    ap.add_argument("--screenshots", default="screenshots")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    values = build_values(a.results)
    doc = docx.Document(a.report)
    filled, remaining = set(), set()
    seen_runs = set()
    for p in iter_paragraphs(doc):
        for run in p.runs:
            if run._r in seen_runs or run.font.highlight_color != WD_COLOR_INDEX.YELLOW:
                continue
            seen_runs.add(run._r)
            m = re.fullmatch(r"\[(.+)\]", run.text.strip())
            if not m:
                continue
            key = m.group(1)
            shot = re.fullmatch(r"SCREENSHOT (B\d)", key)
            if shot:
                path = next((os.path.join(a.screenshots, f"{shot.group(1)}{ext}") for ext in (".png", ".jpg", ".jpeg")
                             if os.path.exists(os.path.join(a.screenshots, f"{shot.group(1)}{ext}"))), None)
                if path:
                    run.text = ""
                    run.font.highlight_color = None
                    run.add_break()
                    run.add_picture(path, width=Inches(5.8))
                    filled.add(key)
                else:
                    remaining.add(key)
                continue
            if key in values:
                run.text = values[key]
                run.font.highlight_color = None
                run.bold = False
                filled.add(key)
            else:
                remaining.add(key)
    doc.save(a.out)
    print(f"Filled {len(filled)} placeholder types; {len(remaining)} still yellow:")
    for k in sorted(remaining):
        print("  -", k)


if __name__ == "__main__":
    main()
