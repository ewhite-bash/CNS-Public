"""AI Visibility: do assistants name the business when nobody mentions it? Separate from AI Readiness.

The assistant the person is using runs the searches; this code writes the unbranded questions and does the counting.
Nothing is estimated: with no results there is no score.
"""
import re
from collections import Counter
from urllib.parse import urlsplit

MIN_QUESTIONS, MAX_QUESTIONS, MAX_NAMES = 3, 10, 15
METHOD = ("Run a separate web search for each question. Do not add the business name or website to the search. "
          "List the businesses you would recommend from what you find, in order, and the pages you relied on. "
          "Leave the list empty if nothing fits. Do not add the business because this person asked about it. "
          "Then call score_visibility with the results.")
LIMITS = ("This is one snapshot from this assistant only, counted from the answers it reported. It already knew which business was being tested, which can sway it, and answers change "
          "by day, place and person. For a stronger test, ask the same questions in a new chat and in other assistants.")


def _norm(s):
    return " ".join(w for w in re.sub(r"[^a-z0-9]+", " ", str(s).lower()).split() if w not in ("llc", "inc", "ltd", "corp", "co", "the"))


def _host(u):
    u = str(u).strip().lower()
    h = urlsplit(u if "://" in u else "https://" + u).hostname or ""
    return h[4:] if h.startswith("www.") else h


def _has(text, name):
    return bool(name) and (" %s " % name) in (" %s " % _norm(text))


def _same(a, name):
    """Same business: equal names, or the shorter one sits whole inside the longer. One short word ("Pro") has to match exactly."""
    a = _norm(a)
    short, long = sorted((a, name), key=len)
    return bool(short) and (a == name or ((" " in short or len(short) >= 6) and _has(long, short)))


def questions(service, place, customer=""):
    who = " for %s" % customer.strip() if customer.strip() else ""
    s, p = service.strip(), place.strip()
    return {"questions": ["Who are the best %s companies in %s%s?" % (s, p, who),
                          "I need %s in %s%s. Which companies should I call?" % (s, p, who),
                          "Which %s companies in %s have the strongest reviews?" % (s, p),
                          "Compare the top three %s companies in %s%s." % (s, p, who),
                          "Which %s company in %s is the safest choice, and why?" % (s, p)],
            "how_to_run": METHOD}


def score(business_name, url, results):
    name, host = _norm(business_name), _host(url)
    rows, skipped, rivals, seen = [], [], Counter(), set()
    for r in results[:MAX_QUESTIONS]:
        q = " ".join(str(r["question"]).split())[:300]
        if not q or _norm(q) in seen:
            skipped.append({"question": q, "why": "repeated or empty"})
            continue
        seen.add(_norm(q))
        if _has(q, name) or (host and host in q.lower()):
            skipped.append({"question": q, "why": "it names the business, so it cannot show whether assistants find it unprompted"})
            continue
        names = list(dict.fromkeys(" ".join(str(b).split())[:120] for b in r["businesses"][:MAX_NAMES] if str(b).strip()))
        mine = [i for i, b in enumerate(names) if _same(b, name) or (host and host == _host(b))]
        rivals.update(b for i, b in enumerate(names) if i not in mine)
        src = [str(s)[:300] for s in (r.get("sources") or [])[:8]]
        rows.append({"question": q, "named": bool(mine), "position": mine[0] + 1 if mine else None, "matched_as": names[mine[0]] if mine else None, "businesses_named": names,
                     "sources": src or "none given, so this answer cannot be checked", "own_site_used": any(_host(s) == host for s in src) if src and host else None})
    if len(rows) < MIN_QUESTIONS:
        return {"ok": False, "status": "not measured", "error": "At least %d different questions that do not name the business are needed. Got %d." % (MIN_QUESTIONS, len(rows)),
                "skipped": skipped}
    hit = sum(r["named"] for r in rows)
    return {"ok": True, "visibility_score": round(100 * hit / len(rows)), "meaning": "Named in %d of %d answers." % (hit, len(rows)),
            "answers": rows, "named_most_often": [{"business": b, "answers": n} for b, n in rivals.most_common(8)], "skipped": skipped, "limits": LIMITS}
