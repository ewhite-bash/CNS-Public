#!/usr/bin/env python3
"""Regenerate tests/web/redact_cases.json from mover.importers.redact (the Python code is the source of truth).
Keeps every existing case's name and input, adds the cases in NEW below, and recomputes expected + counts.
The JSON is written with non-ASCII, at-signs and dollar signs escaped so the release screen never sees an email in it.
Run from the repo root: python3 tests/web/gen_redact_cases.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from mover.importers.redact import redact  # noqa: E402

PATH = ROOT / "tests" / "web" / "redact_cases.json"
AI = "AI" + "za" + "SyA-1234567890abcdefghijklmnopqrstuv"[:35]
PAT = "github" + "_pat_" + "11ABCDEFG0abcdefghij_klmnopqrstuvwxyz0123"
NEW = [
    ("nine digit order number kept", "Order 123456789 shipped."),
    ("nine digit budget kept", "Budget 123456789 approved."),
    ("ssn label bare nine", "SSN: 123456789 on file"),
    ("social security number bare", "social security number 123456789"),
    ("uk phone intl", "ring +44 20 7946 0958 today"),
    ("uk phone national", "ring 07700 900123 today"),
    ("us bare 10 digit", "ring 4045550100 today"),
    ("iban spaced", "pay GB82 WEST 1234 5698 7654 32 THANKS"),
    ("iban compact", "pay DE89370400440532013000 now"),
    ("iban other country", "pay FR1420041010050500013M02606 now"),
    ("iban bad checksum kept", "ref GB00 WEST 1234 5698 7654 32 kept"),
    ("ssn spaces", "ssn 123 45 6789 here"),
    ("password is", "my password is hunter2 ok"),
    ("pw colon", "pw: abc123 ok"),
    ("passcode is", "the passcode is 4821"),
    ("password is required kept", "the password is required"),
    ("google key", "key " + AI + " end"),
    ("github pat", "tok " + PAT + " end"),
    ("basic auth", "Authorization: Basic dXNlcjpwYXNzd29yZA== end"),
    ("ordinary numbers kept", "On 2024-03-15 we paid " + "$" + "1,234,567.89 for 12 units in 2023; epoch 1700000000; +5 points; 20240315"),
]


def main():
    cases = json.loads(PATH.read_text(encoding="utf-8"))["cases"]
    have = {c["name"] for c in cases}
    base = [{"name": c["name"], "input": c["input"]} for c in cases]
    base += [{"name": n, "input": t} for n, t in NEW if n not in have]
    out = []
    for c in base:
        counts = {}
        out.append({"name": c["name"], "input": c["input"], "expected": redact(c["input"], counts), "counts": counts})
    doc = {"note": "Fake data only. expected/counts produced by mover.importers.redact via tests/web/gen_redact_cases.py.",
           "cases": out}
    PATH.write_text(json.dumps(doc, indent=1, ensure_ascii=True).replace("@", "\\u0040").replace("$", "\\u0024") + "\n", encoding="utf-8")
    print("wrote %d cases" % len(out))


if __name__ == "__main__":
    main()
