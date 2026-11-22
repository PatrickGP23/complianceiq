"""Post-redaction PII scan of stored logs (G4 / M4).

Reads the API's structured log events (event = "query") from CloudWatch or from a local file and scans the
stored, already-redacted answer text with Presidio. Any detection is PII that survived redaction.
Writes results/pii_scan.json.

Usage:
  python privacy/pii_scan.py --log-group /ecs/complianceiq --hours 24
  python privacy/pii_scan.py --file logs.jsonl
Generate realistic traffic first, including questions that contain names, emails and phone numbers,
for example: python privacy/pii_probe.py --url http://<alb-dns>
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.redact import Redactor  # noqa: E402


def events_from_cloudwatch(group: str, hours: float, region: str):
    import boto3

    logs = boto3.client("logs", region_name=region)
    start = int((time.time() - hours * 3600) * 1000)
    kwargs = {"logGroupName": group, "startTime": start, "filterPattern": '{ $.event = "query" }'}
    while True:
        resp = logs.filter_log_events(**kwargs)
        for e in resp.get("events", []):
            yield e["message"]
        if "nextToken" not in resp:
            break
        kwargs["nextToken"] = resp["nextToken"]


def events_from_file(path: str):
    with open(path, encoding="utf-8") as f:
        yield from f


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log-group")
    ap.add_argument("--file")
    ap.add_argument("--hours", type=float, default=24)
    ap.add_argument("--region", default=os.environ.get("AWS_REGION", "ap-southeast-2"))
    ap.add_argument("--out", default="results/pii_scan.json")
    a = ap.parse_args()
    source = events_from_cloudwatch(a.log_group, a.hours, a.region) if a.log_group else events_from_file(a.file)
    r = Redactor()
    lines = flagged = tokens = review = 0
    by_type: dict[str, int] = {}
    examples = []
    for raw in source:
        try:
            ev = json.loads(raw[raw.index("{"):])
        except (ValueError, json.JSONDecodeError):
            continue
        if ev.get("event") != "query":
            continue
        lines += 1
        review += bool(ev.get("needs_review"))
        hits = r.scan(ev.get("answer_redacted", ""))
        if hits:
            flagged += 1
            tokens += len(hits)
            for t, _ in hits:
                by_type[t] = by_type.get(t, 0) + 1
            if len(examples) < 5:
                examples.append({"request_id": ev.get("request_id"), "types": [t for t, _ in hits]})
    res = {"engine": r.engine, "log_lines_scanned": lines, "lines_with_pii": flagged, "pii_tokens": tokens,
           "by_type": by_type, "lines_flagged_for_review": review, "examples": examples, "g4_met": lines > 0 and tokens == 0,
           "source": a.log_group or a.file, "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(res, open(a.out, "w"), indent=2)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
