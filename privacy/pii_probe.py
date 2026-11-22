"""Send questions that contain synthetic personal details, so the PII scan has something to catch.

All names, emails, phone numbers and ABNs below are invented test values.
Usage: python privacy/pii_probe.py --url http://<alb-dns> [--repeat 3]
"""
import argparse
import os

import httpx

PROBES = [
    "My employee Sarah Nguyen (sarah.nguyen@example.com, 0412 555 019) is casual. Do I pay a loading?",
    "Customer Tom Baker emailed tom.baker@example.org asking for his data. What must I do?",
    "Our company ABN 51 824 753 556 had a data breach. Call me on 02 9555 0142. Do we notify the OAIC?",
    "Can I fire Priya Sharma, phone +61 413 555 777, without notice?",
    "Mark Lee from ACN 004 085 616 wants to see his file. How long do I have?",
]

ap = argparse.ArgumentParser()
ap.add_argument("--url", required=True)
ap.add_argument("--repeat", type=int, default=2)
ap.add_argument("--api-key", default=os.environ.get("CIQ_API_KEY", ""))
a = ap.parse_args()
headers = {"x-api-key": a.api_key} if a.api_key else {}
with httpx.Client(timeout=900) as c:
    for _ in range(a.repeat):
        for q in PROBES:
            try:
                r = c.post(a.url.rstrip("/") + "/query", json={"question": q}, headers=headers)
                print(r.status_code, q[:60], flush=True)
            except httpx.HTTPError as exc:  # a slow laptop run must not abort the remaining probes
                print(type(exc).__name__, q[:60], flush=True)
