"""Find repeated work in a ChatGPT or Claude.ai export. Offline, stdlib only, no LLM."""
import json
import math
import os
import re
import zipfile
from collections import Counter
from datetime import datetime, timezone

from .redact import redact, TYPES

STOP = set("""a an and are as at be but by can could do does for from give had has have he her him his how i if in into is it
its just like me my no not of on or our out please she so some than that the their them then there these they this to
up us was we were what when where which who will with would you your about also any all more need want help make use
using get got let new write create using one two let's lets""".split())


def _day(ts):
    if ts is None or ts == "":
        return None
    try:
        if isinstance(ts, (int, float)):
            return datetime.fromtimestamp(float(ts), timezone.utc).strftime("%Y-%m-%d")
        return str(ts)[:10] if re.match(r"\d{4}-\d{2}-\d{2}", str(ts)) else None
    except (OverflowError, OSError, ValueError):
        return None


def _parts_text(content):
    if not isinstance(content, dict):
        return ""
    out = []
    for p in content.get("parts") or []:
        if isinstance(p, str):
            out.append(p)
        elif isinstance(p, dict) and isinstance(p.get("text"), str):
            out.append(p["text"])
    if not out and isinstance(content.get("text"), str):
        out.append(content["text"])
    return "\n".join(x for x in out if x)


def _chatgpt_first_user(conv):
    mapping = conv.get("mapping") or {}
    node, chain, seen = conv.get("current_node"), [], set()
    if node is None:  # fall back: a leaf-less export; take any node without children
        kids = {m.get("parent") for m in mapping.values()}
        leaves = [k for k in mapping if k not in kids]
        node = leaves[-1] if leaves else None
    while node and node in mapping and node not in seen:
        seen.add(node)
        chain.append(mapping[node])
        node = mapping[node].get("parent")
    for n in reversed(chain):  # root -> current
        msg = n.get("message")
        if msg and (msg.get("author") or {}).get("role") == "user":
            t = _parts_text(msg.get("content")).strip()
            if t:
                return t, msg.get("create_time")
    return None, None


def _claude_first_user(conv):
    for m in conv.get("chat_messages") or []:
        if m.get("sender") in ("human", "user"):
            t = m.get("text")
            if not t:
                t = "\n".join(c.get("text", "") for c in m.get("content") or [] if isinstance(c, dict))
            if t and t.strip():
                return t.strip(), m.get("created_at")
    return None, None


def _load_json_blobs(paths):
    """Yield one parsed blob at a time (one file or zip member), so only one is in memory."""
    if isinstance(paths, (str, os.PathLike)):
        paths = [paths]
    for p in paths:
        p = str(p)
        if zipfile.is_zipfile(p):
            with zipfile.ZipFile(p) as z:
                for n in sorted(z.namelist()):
                    b = os.path.basename(n)
                    if b.startswith("conversations") and b.endswith(".json"):
                        yield json.loads(z.read(n).decode("utf-8"))
        elif os.path.isdir(p):
            for b in sorted(os.listdir(p)):
                if b.startswith("conversations") and b.endswith(".json"):
                    with open(os.path.join(p, b), encoding="utf-8") as f:
                        yield json.load(f)
        else:
            with open(p, encoding="utf-8") as f:
                yield json.load(f)


def read_conversations(paths):
    """Yield (day, first_user_text) per conversation. Text is NOT yet redacted."""
    for blob in _load_json_blobs(paths):
        if isinstance(blob, dict):
            blob = blob.get("conversations") or [blob]
        for conv in blob:
            if not isinstance(conv, dict):
                continue
            if "mapping" in conv:
                text, ts = _chatgpt_first_user(conv)
                ts = conv.get("create_time") or ts
            elif "chat_messages" in conv:
                text, ts = _claude_first_user(conv)
                ts = conv.get("created_at") or ts
            else:
                continue
            if text:
                yield _day(ts), text


def tokens(text):
    text = re.sub(r"https?://\S+|www\.\S+", " ", text.lower())
    text = re.sub(r"\[redacted-[a-z-]+\]", " ", text)
    out = []
    for w in re.findall(r"[a-z][a-z']+", text):
        w = w.strip("'")
        if len(w) >= 3 and w not in STOP:
            out.append(w)
    return out


MAX_CANDIDATES = 40       # per-document cap on centroids compared exactly
COMMON_DF = 0.2           # tokens in more than this share of docs do not nominate candidates


def cluster(docs, threshold=0.3):
    """docs: list of token lists. Returns (members, centroids) (incremental centroid).

    An inverted index (token -> centroids holding it) means a document is compared only with centroids
    that share a token; if more than MAX_CANDIDATES share one, only the best by shared idf weight are
    scored exactly. Small inputs are compared exhaustively, so results match the plain algorithm."""
    n = len(docs)
    df = Counter(t for d in docs for t in set(d))
    idf = {t: math.log((1 + n) / (1 + c)) + 1.0 for t, c in df.items()}
    common = {t for t, c in df.items() if n >= 100 and c > COMMON_DF * n}
    cents, norm2, members, index = [], [], [], {}
    for i, d in enumerate(docs):
        tf = Counter(d)
        v = {t: (1 + math.log(c)) * idf[t] for t, c in tf.items()}
        nv2 = sum(x * x for x in v.values())
        nv = math.sqrt(nv2)
        cand = {}
        for t in v:
            if t in common:
                continue
            for ci in index.get(t, ()):
                cand[ci] = cand.get(ci, 0.0) + v[t]
        if not cand and common:  # only common tokens: fall back to the most recent centroids
            cand = {ci: 0.0 for ci in range(max(0, len(cents) - MAX_CANDIDATES), len(cents))}
        if len(cand) > MAX_CANDIDATES:
            keep = sorted(cand, key=lambda ci: (-cand[ci], ci))[:MAX_CANDIDATES]
            cand = dict.fromkeys(keep)
        best, bi = 0.0, -1
        for ci in sorted(cand):
            c = cents[ci]
            nc = math.sqrt(norm2[ci])
            if not nc or not nv:
                continue
            s = sum(x * c.get(k, 0.0) for k, x in v.items()) / (nv * nc)
            if s > best:
                best, bi = s, ci
        if bi >= 0 and best >= threshold:
            c = cents[bi]
            add = 0.0
            for k, x in v.items():
                old = c.get(k, 0.0)
                add += 2 * old * x + x * x
                c[k] = old + x
                if old == 0.0:
                    index.setdefault(k, set()).add(bi)
            norm2[bi] += add
            members[bi].append(i)
        else:
            ci = len(cents)
            cents.append(dict(v))
            norm2.append(nv2)
            members.append([i])
            for k in v:
                index.setdefault(k, set()).add(ci)
    return members, cents


def import_history(paths, out_dir, since=None, min_repeats=2, include_samples=False):
    """Stream conversations: redact and tokenize each one at once, keep only day + tokens
    (plus a 160-character redacted sample when include_samples is on)."""
    counts = {}
    days_, docs_, samples = [], [], []
    total = 0
    for day, text in read_conversations(paths):
        total += 1
        if since and day and day < since:
            continue
        red = redact(text, counts)
        days_.append(day)
        docs_.append(tokens(red))
        samples.append(re.sub(r"\s+", " ", red)[:160] if include_samples else None)
    used = len(days_)
    keep = [i for i, d in enumerate(docs_) if d]
    members, cents = cluster([docs_[i] for i in keep]) if keep else ([], [])
    cands = []
    for m, cent in zip(members, cents):
        idx = [keep[j] for j in m]
        days = sorted({days_[i] for i in idx if days_[i]})
        if len(days) < min_repeats:
            continue
        # a label word must appear in at least two conversations of the cluster, or it is likely a name
        seen = Counter(t for i in idx for t in set(docs_[i]))
        top = [k for k, _ in sorted(cent.items(), key=lambda kv: -kv[1]) if seen[k] >= 2][:6]
        c = {
            "label_terms": top,
            "count": len(idx),
            "distinct_days": len(days),
            "first_date": days[0], "last_date": days[-1],
        }
        if include_samples:
            c["samples"] = [samples[i] for i in idx[:3]]
        cands.append(c)
    cands.sort(key=lambda c: -(c["count"] * c["distinct_days"]))
    for n, c in enumerate(cands, 1):
        c["cluster_id"] = n
        c["rank_score"] = c["count"] * c["distinct_days"]
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "candidates.json"), "w", encoding="utf-8") as f:
        json.dump(cands, f, indent=2)
    with open(os.path.join(os.path.dirname(__file__), "history_prompt.md"), encoding="utf-8") as f:
        tpl = f.read()
    prompt = tpl.replace("{{COUNT}}", str(len(cands))).replace("{{CANDIDATES}}", json.dumps(cands, indent=2))
    with open(os.path.join(out_dir, "DRAFT-SKILLS-PROMPT.md"), "w", encoding="utf-8") as f:
        f.write(prompt)
    lines = ["# Redaction report", "",
             "Counts only. Values are never written. Redaction ran before anything was saved.", "",
             "| Type | Count |", "|---|---|"]
    lines += ["| %s | %d |" % (t, counts.get(t, 0)) for t in TYPES]
    with open(os.path.join(out_dir, "REDACTION-REPORT.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return {"conversations_read": total, "conversations_used": used,
            "candidates": len(cands), "redactions": counts, "out_dir": str(out_dir)}
