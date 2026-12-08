"""assistant.json: load, validate, missing-input inventory."""
import hashlib
import json
import re
import unicodedata
from pathlib import Path

SOURCES = ("chatgpt-gpt", "gemini-gem")
SHARED = ("private", "link", "public", "workspace")
AUTH = ("none", "api_key", "oauth")
CAPS = ("web_search", "image_generation", "code_execution", "canvas")

CAPTURE_GUIDE = """# Capture guide: copy your assistant by hand

No official export exists, so copy each field into assistant.json yourself.
Menu labels change; if one differs, look for the closest match.

- name, description: top of the editor (GPT: Configure tab; Gem: the Gem editor).
- instructions: the Instructions box. Copy all of it, exactly. Do not tidy it.
- conversation_starters: the starter prompts under the instructions (if any).
- knowledge_files: download each file you uploaded to Knowledge and put it next to
  assistant.json; list it as {"path": "file.pdf", "note": "what it is"}.
- capabilities: the toggles (web search, image generation, code execution, canvas).
- actions (GPTs only): for each action copy the OpenAPI schema into a .json file
  next to assistant.json; note its authentication type and privacy policy URL.
- model, shared, has_unpublished_draft: from the editor and the share settings.

Anything you leave empty is listed as "not provided" in the report.
"""


def slugify(s):
    """Stable ASCII slug. Accents are transliterated (Cafe from the accented form); a name with no Latin
    letters or digits gets "assistant-" plus a short hash of the name, so different names never collide."""
    raw = str(s)
    folded = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")[:64].strip("-")
    if not slug:
        return "assistant-" + hashlib.sha256(raw.strip().encode("utf-8")).hexdigest()[:8]
    return slug


def blank(name, instructions, source="chatgpt-gpt"):
    return {
        "source": source, "name": name, "description": "", "instructions": instructions,
        "conversation_starters": [], "knowledge_files": [],
        "capabilities": {}, "actions": [], "model": None, "shared": None,
        "has_unpublished_draft": None,
    }


def load(path):
    """Return (assistant dict, base directory). Raises ValueError on invalid input."""
    p = Path(path)
    if p.is_dir():
        p = p / "assistant.json"
    try:
        a = json.loads(p.read_bytes().decode("utf-8-sig"))
    except (OSError, ValueError) as e:
        raise ValueError(f"cannot read {p}: {e}")
    if not isinstance(a, dict):
        raise ValueError("assistant.json must be a JSON object")
    errs = validate(a, p.parent)
    if errs:
        raise ValueError("assistant.json problems:\n- " + "\n- ".join(errs))
    return a, p.parent


def _inside(base, rel):
    if not isinstance(rel, str) or not rel or Path(rel).is_absolute():
        return None
    f = (Path(base) / rel).resolve()
    try:
        f.relative_to(Path(base).resolve())
    except ValueError:
        return None
    return f


def validate(a, base):
    e = []
    if a.get("source") not in SOURCES:
        e.append(f"source must be one of {SOURCES}")
    for k in ("name", "instructions"):
        if not isinstance(a.get(k), str) or not a.get(k).strip():
            e.append(f"{k} is required (non-empty string)")
    if a.get("description") is not None and not isinstance(a.get("description"), str):
        e.append("description must be a string")
    st = a.get("conversation_starters", [])
    if not isinstance(st, list) or not all(isinstance(s, str) for s in st):
        e.append("conversation_starters must be a list of strings")
    seen = set()
    kf = a.get("knowledge_files", [])
    if not isinstance(kf, list):
        e.append("knowledge_files must be a list")
        kf = []
    for i, k in enumerate(kf):
        f = _inside(base, k.get("path")) if isinstance(k, dict) else None
        if f is None:
            e.append(f"knowledge_files[{i}].path must be a relative path inside the assistant folder")
        elif not f.is_file():
            e.append(f"knowledge file not found: {k['path']}")
        elif f.name.casefold() in seen:
            e.append(f"two knowledge files share the name {f.name} (names are compared ignoring case)")
        else:
            seen.add(f.name.casefold())
    caps = a.get("capabilities", {})
    if not isinstance(caps, dict) or not all(isinstance(v, bool) for v in caps.values()):
        e.append("capabilities must be an object of booleans")
    elif set(caps) - set(CAPS):
        e.append(f"unknown capabilities: {sorted(set(caps) - set(CAPS))}")
    acts = a.get("actions", [])
    if not isinstance(acts, list):
        e.append("actions must be a list")
        acts = []
    names = set()
    for i, ac in enumerate(acts):
        if not isinstance(ac, dict) or not isinstance(ac.get("name"), str) or not ac["name"].strip():
            e.append(f"actions[{i}].name is required")
            continue
        if slugify(ac["name"]) in names:
            e.append(f"actions[{i}].name duplicates another action")
        names.add(slugify(ac["name"]))
        f = _inside(base, ac.get("openapi_file"))
        if f is None or not f.is_file():
            e.append(f"actions[{i}].openapi_file not found: {ac.get('openapi_file')}")
        if ac.get("auth", "none") not in AUTH:
            e.append(f"actions[{i}].auth must be one of {AUTH}")
    if a.get("model") is not None and not isinstance(a.get("model"), str):
        e.append("model must be a string or null")
    if a.get("shared") not in (None,) + SHARED:
        e.append(f"shared must be null or one of {SHARED}")
    if a.get("has_unpublished_draft") not in (None, True, False):
        e.append("has_unpublished_draft must be true, false or null")
    return e


def inventory(a):
    """Every empty field, as (field, text). Never assumed, always listed."""
    out = []
    if not (a.get("description") or "").strip():
        out.append(("description", "not provided"))
    if not a.get("conversation_starters"):
        out.append(("conversation_starters", "not provided"))
    if not a.get("knowledge_files"):
        out.append(("knowledge_files", "not provided"))
    caps = a.get("capabilities") or {}
    for c in CAPS:
        if c not in caps:
            out.append((f"capabilities.{c}", "not provided"))
    if not a.get("actions"):
        out.append(("actions", "not provided"))
    for ac in a.get("actions") or []:
        for k in ("auth", "privacy_url"):
            if not ac.get(k):
                out.append((f"actions[{ac['name']}].{k}", "not provided"))
    for k in ("model", "shared", "has_unpublished_draft"):
        if a.get(k) is None:
            out.append((k, "not provided"))
    return out


def knowledge(a, base):
    """[(file name, bytes, note)] in listed order."""
    res = []
    for k in a.get("knowledge_files") or []:
        f = _inside(base, k["path"])
        res.append((f.name, f.read_bytes(), k.get("note", "") or ""))
    return res
