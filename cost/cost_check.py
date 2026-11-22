"""Actual AWS spend for ComplianceIQ from Cost Explorer (G3).

Prerequisite: activate the "Project" cost allocation tag in Billing > Cost allocation tags (takes up to
24 hours to appear). Terraform tags every resource Project = ComplianceIQ.

Reports the actual spend for the period, the daily run rate, and a 30-day projection, in USD and AUD.
Writes results/cost.json.

Usage: python cost/cost_check.py --start 2026-11-02 --end 2026-11-09 [--fx 1.55]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os

import boto3

ap = argparse.ArgumentParser()
ap.add_argument("--start", required=True, help="YYYY-MM-DD inclusive")
ap.add_argument("--end", required=True, help="YYYY-MM-DD exclusive")
ap.add_argument("--fx", type=float, default=1.55, help="AUD per USD (same rate as the A2 cost model)")
ap.add_argument("--tag", default="ComplianceIQ")
ap.add_argument("--out", default="results/cost.json")
a = ap.parse_args()

ce = boto3.client("ce", region_name="us-east-1")
resp = ce.get_cost_and_usage(
    TimePeriod={"Start": a.start, "End": a.end}, Granularity="DAILY", Metrics=["UnblendedCost"],
    Filter={"Tags": {"Key": "Project", "Values": [a.tag]}},
    GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
)
by_service: dict[str, float] = {}
days = 0
for day in resp["ResultsByTime"]:
    days += 1
    for g in day["Groups"]:
        by_service[g["Keys"][0]] = by_service.get(g["Keys"][0], 0.0) + float(g["Metrics"]["UnblendedCost"]["Amount"])
total = sum(by_service.values())
daily = total / days if days else 0.0
res = {
    "period": {"start": a.start, "end": a.end, "days": days},
    "total_usd": round(total, 2), "total_aud": round(total * a.fx, 2),
    "daily_usd": round(daily, 2), "projected_30d_aud": round(daily * 30 * a.fx, 2),
    "by_service_usd": {k: round(v, 2) for k, v in sorted(by_service.items(), key=lambda kv: -kv[1])},
    "fx_aud_per_usd": a.fx, "ceiling_aud": 180, "model_aud": 109.94,
    "g3_met": daily * 30 * a.fx <= 180,
    "generated": dt.datetime.now().isoformat(timespec="seconds"),
}
os.makedirs(os.path.dirname(a.out), exist_ok=True)
json.dump(res, open(a.out, "w"), indent=2)
print(json.dumps(res, indent=2))
