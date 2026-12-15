#!/usr/bin/env python3
"""Fail on banned terms, price patterns, stray emails or absolute home paths in every shipped file."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Private terms (internal names) live in an untracked local file so they never ship.
# Without it only the non-private checks run, and main() exits non-zero with a clear message.
_TERMS = ROOT / ".release-terms.local"
HAVE_TERMS = _TERMS.is_file()
BANNED = ([l.strip().lower() for l in _TERMS.read_text(encoding="utf-8").splitlines()
           if l.strip() and not l.startswith("#")] if HAVE_TERMS else [])
MISSING_MSG = ("release_check: missing .release-terms.local (one private term per line); "
               "private-term screen did NOT run, so this is not a pass")
ALLOWED_EMAIL = "info@cloudnsite.com"
PRICE = re.compile(r"\$\s?\d")
# A wage band the USER picks ("$25 to $50 an hour") is not a CloudNSite price; anything else still fails.
HOURLY = re.compile(r"\$\s?\d[\d,.]*(?:\s+to\s+\$\s?\d[\d,.]*)?\s+(?:an|per|a)\s+hour")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
HOMEPATH = re.compile(r"(?i)(/home/[A-Za-z0-9_.-]+|/Users/[A-Za-z0-9_.-]+|[A-Z]:\\Users\\|/mnt/[a-z]/Users)")
SKIP_DIRS = {".git", "dist", "__pycache__", "docs"}  # docs/ holds the internal spec and is not shipped


def scan_text(text, name="<text>"):
    hits = []
    low = text.lower()
    for n, t in enumerate(BANNED, 1):  # never print the term itself, only its number in the local file
        i = low.find(t)
        if i >= 0:
            hits.append(f"{name}: private term #{n} (line {text.count(chr(10), 0, i) + 1})")
    covered = set()
    for m in HOURLY.finditer(text):  # only plausible wages (up to $300 an hour) pass
        amounts = [float(x.replace(",", "")) for x in re.findall(r"\$\s?(\d[\d,]*(?:\.\d+)?)", m.group(0))]
        if amounts and max(amounts) <= 300:
            covered.update(m.start() + n.start() for n in PRICE.finditer(m.group(0)))
    m = next((x for x in PRICE.finditer(text) if x.start() not in covered), None)
    if m:
        hits.append(f"{name}: price pattern '{m.group(0)}'")
    m = HOMEPATH.search(text)
    if m:
        hits.append(f"{name}: absolute home path '{m.group(0)}'")
    for m in EMAIL.finditer(text):
        if m.group(0).lower() != ALLOWED_EMAIL:
            hits.append(f"{name}: email '{m.group(0)}' (only {ALLOWED_EMAIL} is allowed)")
    return hits


def files(root):
    """Files that would be published: git-tracked plus untracked-but-not-ignored when in a git repo
    (internal folders excluded via .git/info/exclude never ship); every file otherwise."""
    import subprocess
    root = Path(root)
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                             capture_output=True, check=True).stdout.decode("utf-8")
        top = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"],
                             capture_output=True, check=True).stdout.decode().strip()
        if Path(top).resolve() != root.resolve():
            raise ValueError("not the repo root")
        cand = [root / n for n in out.split("\0") if n]
    except Exception:
        cand = sorted(root.rglob("*"))
    for p in sorted(cand):
        if p.is_file() and p.name != ".release-terms.local" and not (set(p.relative_to(root).parts) & SKIP_DIRS):
            yield p


def scan_tree(root):
    hits = []
    for p in files(root):
        rel = str(p.relative_to(root))
        hits += scan_text(rel, rel + " (path)")
        try:
            hits += scan_text(p.read_bytes().decode("utf-8"), rel)
        except UnicodeDecodeError:
            raw = p.read_bytes().decode("latin-1").lower()
            hits += [f"{rel}: private term #{n} in binary" for n, t in enumerate(BANNED, 1) if t in raw]
    return hits


def main(argv):
    require = "--require-private" in argv
    argv = [a for a in argv if a != "--require-private"]
    root = Path(argv[1]) if len(argv) > 1 else ROOT
    hits = scan_tree(root)
    if not HAVE_TERMS:
        print(MISSING_MSG if require else "release_check: no .release-terms.local here, so only the public checks ran "
              "(maintainers run with --require-private)", file=sys.stderr)
    for h in hits:
        print("FAIL", h)
    n = sum(1 for _ in files(root))
    print(f"release_check: {n} files screened, {len(hits)} problem(s)")
    return 1 if (hits or (require and not HAVE_TERMS)) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
