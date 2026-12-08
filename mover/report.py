"""REPORT.md and report.json: what each move keeps, changes, loses or needs rebuilt."""
import json
from pathlib import Path

from . import brand, model, platforms


def _safe(s):
    """Escape control characters so a hostile name cannot drive the reader's terminal."""
    import re as _re
    return _re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029\ufeff]", lambda m: "\\u%04x" % ord(m.group(0)), str(s))


def relevant(a):
    f = ["instructions"]
    if a.get("knowledge_files"):
        f.append("knowledge_files")
    if a.get("conversation_starters"):
        f.append("conversation_starters")
    for c in model.CAPS:
        if (a.get("capabilities") or {}).get(c):
            f.append(c)
    if a.get("actions"):
        f.append("actions")
    if a.get("model"):
        f.append("model")
    if a.get("shared"):
        f.append("shared")
    if a.get("has_unpublished_draft"):
        f.append("has_unpublished_draft")
    return f


def build_report(a, targets):
    feats = relevant(a)
    rep = {
        "tool": brand.NAME, "homepage": brand.HOMEPAGE, "source": a["source"], "assistant": a["name"],
        "dates": platforms.DATES[a["source"]], "not_provided": [{"field": f, "status": s} for f, s in model.inventory(a)],
        "limits": platforms.LIMITS, "vendor_migration": platforms.VENDOR[a["source"]], "targets": {},
    }
    n = len(a["instructions"])
    rep["instruction_length"] = {"characters": n, "gpt_limit": 8000, "gpt_limit_verified": False,
                                 "over_gpt_limit": a["source"] == "chatgpt-gpt" and n > 8000}
    for t in targets:
        rows = [platforms.TARGET_ROWS[t][f] for f in feats]
        rep["targets"][t] = {"rows": rows, "unknown": platforms.UNKNOWNS[t],
                             "summary": {s: [r["feature"] for r in rows if r["status"] == s] for s in platforms.STATUSES}}
    return rep


def render_md(rep):
    L = [f"# Move report: {_safe(rep['assistant'])}", "", f"Made with {rep['tool']} ({rep['homepage']}). Source: {rep['source']}.",
         "", rep["dates"], "", "Everything below was computed on your machine; nothing was uploaded.", ""]
    il = rep["instruction_length"]
    L += [f"Instructions: {il['characters']} characters." + (" Over the 8000 GPT limit (figure unverified); check the copy." if il["over_gpt_limit"] else ""), ""]
    for t, d in rep["targets"].items():
        L += [f"## Target: {t}", "", "| Item | Result | What happens | Checked | Source |", "|---|---|---|---|---|"]
        for r in d["rows"]:
            L.append(f"| {r['feature']} | {r['status']} | {r['note']} | {r['checked']} | {r['source']} |")
        s = d["summary"]
        L += ["", "Kept: " + (", ".join(s["kept"]) or "none") + ". Changed: " + (", ".join(s["changed"]) or "none")
              + ". Lost: " + (", ".join(s["lost"]) or "none") + ". Needs rebuild: " + (", ".join(s["needs-rebuild"]) or "none") + ".", ""]
        L += [f"- {u}" for u in d["unknown"]] + [""]
    v = rep["vendor_migration"]
    L += [f"## {v['title']}", "", f"Source: {v['source']}", "", "| Item | Result | What happens | Checked |", "|---|---|---|---|"]
    L += [f"| {r['feature']} | {r['status']} | {r['note']} | {r['checked']} |" for r in v["rows"]]
    L += ["", "## Limits checked", "", "| Item | Value | Checked | Source | Note |", "|---|---|---|---|---|"]
    L += [f"| {x['item']} | {x['value']} {x['unit']} | {x['checked']} | {x['source'] or 'none (unverified)'} | {x['note']} |" for x in rep["limits"]]
    L += ["", "## Not provided", ""]
    L += [f"- {x['field']}: {x['status']}" for x in rep["not_provided"]] or ["- nothing missing"]
    L += ["", brand.REBUILD_LINE, ""]
    return "\n".join(L)


def write(rep, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "REPORT.md").write_text(render_md(rep), encoding="utf-8")
