#!/usr/bin/env python3
"""Benchmark history clustering on synthetic conversations.

Usage: python3 scripts/bench_history.py [N=50000] [--max-seconds 60] [--max-mb 300]
Writes N fake conversations (many topics, shared filler words, a few fake PII values) into a temp folder in
chunked conversations-NNN.json files, then runs import_history in a fresh process and reports wall time and
peak memory (ru_maxrss). Exit code 1 if over the limits."""
import json
import os
import random
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def make_files(folder, n, topics=400, chunk=5000, seed=7):
    rnd = random.Random(seed)
    pool = ["qz" + "".join(chr(97 + (i // 26 ** k) % 26) for k in range(3)) for i in range(6000)]
    filler = ["report", "weekly", "client", "update", "draft", "summary", "please", "email", "notes", "plan"]
    tvocab = [rnd.sample(pool, 14) for _ in range(topics)]
    base = 1760000000
    written = 0
    for part in range((n + chunk - 1) // chunk):
        convs = []
        for _ in range(min(chunk, n - written)):
            t = rnd.randrange(topics)
            words = rnd.sample(tvocab[t], 9) + rnd.sample(filler, 3) + rnd.sample(pool, 2)
            rnd.shuffle(words)
            text = "Write the " + " ".join(words) + (" email jane%d" % t + "@" + "example.test" if rnd.random() < 0.05 else "")
            ts = base + rnd.randrange(60) * 86400
            convs.append({"create_time": ts, "current_node": "u", "mapping": {
                "r": {"parent": None, "message": None},
                "u": {"parent": "r", "message": {"author": {"role": "user"}, "create_time": ts,
                                                 "content": {"parts": [text]}}}}})
        written += len(convs)
        with open(os.path.join(folder, "conversations-%03d.json" % part), "w") as f:
            json.dump(convs, f)


def child(folder, out):
    import resource
    sys.path.insert(0, ROOT)
    from mover.importers.history import import_history
    t0 = time.time()
    s = import_history(folder, out)
    print(json.dumps({"seconds": time.time() - t0, "mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
                      "candidates": s["candidates"], "conversations": s["conversations_read"]}))


def bench(n):
    with tempfile.TemporaryDirectory() as d:
        make_files(d, n)
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--child", d, os.path.join(d, "out")],
                           capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])


def main(argv):
    if argv[1:2] == ["--child"]:
        child(argv[2], argv[3])
        return 0
    args = [a for a in argv[1:] if not a.startswith("--")]
    n = int(args[0]) if args else 50000
    ms = float(argv[argv.index("--max-seconds") + 1]) if "--max-seconds" in argv else 60.0
    mm = float(argv[argv.index("--max-mb") + 1]) if "--max-mb" in argv else 300.0
    r = bench(n)
    print("n=%d seconds=%.1f peak_mb=%.0f candidates=%d" % (n, r["seconds"], r["mb"], r["candidates"]))
    return 0 if r["seconds"] <= ms and r["mb"] <= mm else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
