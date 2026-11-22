"""Milestone M3 smoke test: 10 regulatory questions against a deployed endpoint.

Pass criterion: every query returns HTTP 200 with a non-empty answer and the disclaimer.
Writes results/smoke.json.

Usage:
  python smoke/smoke_test.py --url http://<alb-dns> [--api-key KEY] [--timeout 600]
"""
from __future__ import annotations

import argparse
import json
import os
import time

import httpx

HERE = os.path.dirname(os.path.abspath(__file__))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--api-key", default=os.environ.get("CIQ_API_KEY", ""))
    ap.add_argument("--timeout", type=float, default=600)
    ap.add_argument("--out", default=os.path.join(HERE, "..", "results", "smoke.json"))
    a = ap.parse_args()
    questions = json.load(open(os.path.join(HERE, "questions.json")))
    headers = {"x-api-key": a.api_key} if a.api_key else {}
    rows, passed = [], 0
    with httpx.Client(timeout=a.timeout) as c:
        for q in questions:
            t0 = time.perf_counter()
            try:
                r = c.post(a.url.rstrip("/") + "/query", json={"question": q}, headers=headers)
                body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
                ok = r.status_code == 200 and bool(body.get("answer")) and bool(body.get("disclaimer"))
                status = r.status_code
            except httpx.HTTPError as exc:
                ok, status, body = False, str(exc), {}
            passed += ok
            rows.append({"question": q, "status": status, "ok": ok, "seconds": round(time.perf_counter() - t0, 2),
                         "in_scope": body.get("in_scope")})
            print(f"{'PASS' if ok else 'FAIL'}  {rows[-1]['seconds']:>7}s  {q}")
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump({"passed": passed, "total": len(questions), "results": rows}, open(a.out, "w"), indent=2)
    print(f"\n{passed}/{len(questions)} passed -> {a.out}")
    raise SystemExit(0 if passed == len(questions) else 1)


if __name__ == "__main__":
    main()
