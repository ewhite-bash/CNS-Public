"""SKILL.md rendering. Instructions are placed verbatim; nothing is rewritten."""
import json
import re

from .model import slugify


_ODD = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029\ufeff]")


def yq(s):
    """YAML double-quoted scalar; control and line-separator characters become \\uXXXX escapes."""
    return _ODD.sub(lambda m: "\\u%04x" % ord(m.group(0)), json.dumps(s, ensure_ascii=False))


def description(a):
    base = re.sub(r"\s+", " ", (a.get("description") or "").strip())
    starters = [re.sub(r"\s+", " ", s.strip()).replace('"', "'") for s in a.get("conversation_starters") or [] if s.strip()]
    if starters:
        use = "Use when the user asks for help such as: " + "; ".join(f'"{s}"' for s in starters[:5]) + "."
    else:
        use = f"Use when the user wants help with {a['name'].strip()}."
    text = (base + " " + use).strip() if base else use
    if len(text) > 1024:
        text = text[:1021].rstrip() + "..."
    return text


def skill_md(a, knowledge):
    """Return bytes of SKILL.md. knowledge = [(name, bytes, note)]."""
    head = f"---\nname: {yq(slugify(a['name']))}\ndescription: {yq(description(a))}\n---\n\n"
    refs = "\n".join(f"- references/{n}" + (f" - {note}" if note else "") for n, _, note in knowledge) or "- none provided"
    starters = "\n".join(f"- {s}" for s in a.get("conversation_starters") or []) or "- none provided"
    body = a["instructions"] + "\n\n## Reference files\n\n" + refs + "\n\n## Conversation starters\n\n" + starters + "\n"
    return (head + body).encode("utf-8")
