"""Load test (G1 / M5): closed-loop concurrent users against the deployed API.

This Python runner mirrors the Gatling scenario in loadtest/gatling and writes machine-readable results
for the report. Run each scenario separately:

  python loadtest/loadtest.py --url http://<alb-dns> --users 10 --duration 120 --label baseline
  python loadtest/loadtest.py --url http://<alb-dns> --users 50 --duration 600 --label peak

Each virtual user sends a question, waits for the answer (or the timeout), then sends the next one.
Results are appended to results/loadtest.json: p50, p95, p99, max, error and timeout rates, throughput.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import statistics
import time

import httpx

HERE = os.path.dirname(os.path.abspath(__file__))


def pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p / 100
    f, c = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[f] + (s[c] - s[f]) * (k - f), 3)


async def user(client, url, questions, headers, deadline, timeout, out):
    while time.monotonic() < deadline:
        q = random.choice(questions)
        t0 = time.monotonic()
        try:
            r = await client.post(url, json={"question": q}, headers=headers, timeout=timeout)
            out.append({"t": t0, "s": time.monotonic() - t0, "status": r.status_code})
        except httpx.TimeoutException:
            out.append({"t": t0, "s": time.monotonic() - t0, "status": "timeout"})
        except httpx.HTTPError as exc:
            out.append({"t": t0, "s": time.monotonic() - t0, "status": type(exc).__name__})


async def run(a) -> dict:
    questions = json.load(open(os.path.join(HERE, "..", "smoke", "questions.json")))
    headers = {"x-api-key": a.api_key} if a.api_key else {}
    out: list[dict] = []
    deadline = time.monotonic() + a.duration
    limits = httpx.Limits(max_connections=a.users + 5)
    async with httpx.AsyncClient(limits=limits) as client:
        tasks = []
        for i in range(a.users):
            tasks.append(asyncio.create_task(user(client, a.url.rstrip("/") + "/query", questions, headers,
                                                  deadline, a.timeout, out)))
            await asyncio.sleep(a.ramp / max(a.users, 1))
        await asyncio.gather(*tasks)
    ok = [r["s"] for r in out if r["status"] == 200]
    total = len(out)
    return {
        "label": a.label, "users": a.users, "duration_s": a.duration, "timeout_s": a.timeout,
        "requests": total, "successful": len(ok),
        "error_rate_pct": round(100 * (total - len(ok)) / total, 1) if total else None,
        "timeouts": sum(1 for r in out if r["status"] == "timeout"),
        "status_counts": {str(k): sum(1 for r in out if r["status"] == k) for k in {r["status"] for r in out}},
        "p50_s": pct(ok, 50), "p95_s": pct(ok, 95), "p99_s": pct(ok, 99), "max_s": round(max(ok), 3) if ok else None,
        "mean_s": round(statistics.mean(ok), 3) if ok else None,
        "throughput_rpm": round(60 * len(ok) / a.duration, 2),
        "g1_target_met": bool(ok) and pct(ok, 95) <= 3.0 and len(ok) == total,
        "url": a.url, "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--users", type=int, default=10)
    ap.add_argument("--duration", type=int, default=120)
    ap.add_argument("--ramp", type=float, default=10, help="seconds to start all users")
    ap.add_argument("--timeout", type=float, default=300)
    ap.add_argument("--label", default="run")
    ap.add_argument("--api-key", default=os.environ.get("CIQ_API_KEY", ""))
    ap.add_argument("--out", default=os.path.join(HERE, "..", "results", "loadtest.json"))
    a = ap.parse_args()
    res = asyncio.run(run(a))
    print(json.dumps(res, indent=2))
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    data = json.load(open(a.out)) if os.path.exists(a.out) else {}
    data[a.label] = res
    json.dump(data, open(a.out, "w"), indent=2)


if __name__ == "__main__":
    main()
