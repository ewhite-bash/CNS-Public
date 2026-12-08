#!/usr/bin/env python3
"""Check mover.importers.redact against tests/web/redact_cases.json (the same file the JS test uses).
Run from the repo root: python3 tests/web/check_redact_parity.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from mover.importers.redact import redact  # noqa: E402

cases = json.loads((ROOT / "tests" / "web" / "redact_cases.json").read_text(encoding="utf-8"))["cases"]
bad = 0
for c in cases:
    counts = {}
    out = redact(c["input"], counts)
    if out != c["expected"] or counts != c["counts"]:
        bad += 1
        print("MISMATCH", c["name"], repr(out), counts)
print("%d cases, %d mismatches" % (len(cases), bad))
sys.exit(1 if bad else 0)
