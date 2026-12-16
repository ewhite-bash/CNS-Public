"""One skills library you own: skills/<id>/SKILL.md (+references/), context/business.md, library.json."""
import json
import os
import re
import shutil
from pathlib import Path

from . import model
from .model import slugify

LIB_VERSION = 1
BUSINESS_TEMPLATE = """# Business context

Every skill in this library reads this file first. Fill it in once; outputs then sound like your business in every AI.

## Company

## Services

## Tone and voice

## Terms and policies
"""
CONTEXT_SECTION = (
    "\n## Business context\n\nIf a business context file is available (references/business-context.md, "
    "references/business.md, or context/business.md in the library), read it first and follow its company details, tone and terms.\n"
)


_KEY = re.compile(r"^([A-Za-z0-9_.-]+)\s*:(?:\s+(.*))?$")
_BLOCK = re.compile(r"^([>|])([+-]?)(\d?)(?:\s+#.*)?$")


def _block_scalar(style, chomp, lines):
    ind = min((len(l) - len(l.lstrip(" \t")) for l in lines if l.strip()), default=0)
    lines = [l[ind:] if l.strip() else "" for l in lines]
    while lines and not lines[-1]:
        lines.pop()
    if style == "|":
        text = "\n".join(lines)
    else:  # folded: single newlines become spaces, blank lines become newlines
        text, para, blanks = "", [], 0
        for l in lines + [None]:
            if l:
                para.append(l.strip())
            elif l == "" and para:
                text += ("\n" * max(blanks, 1) if text else "") + " ".join(para)
                para, blanks = [], 1
            elif l == "":
                blanks += 1
            else:  # end
                if para:
                    text += ("\n" * max(blanks, 1) if text else "") + " ".join(para)
    return text if chomp == "-" or not text else text + "\n"


def _flow_scalar(v, cont):
    """Quoted or plain scalar; `cont` = following indented lines (multi-line quoted or plain)."""
    if v.startswith('"'):
        joined = " ".join([v] + [c.strip() for c in cont])
        try:
            return json.loads(joined)
        except ValueError:
            pass
        m = re.match(r'^"((?:[^"\\]|\\.)*)"', joined)
        if m:
            try:
                return json.loads('"' + m.group(1) + '"')
            except ValueError:
                return m.group(1)
        return v.strip('"')
    if v.startswith("'"):
        joined = " ".join([v] + [c.strip() for c in cont])
        m = re.match(r"^'((?:[^']|'')*)'", joined)
        return (m.group(1) if m else v.strip("'")).replace("''", "'")
    v = re.sub(r"\s+#.*$", "", v).strip()
    return " ".join([v] + [c.strip() for c in cont]).strip()


def parse_frontmatter(text):
    """Return (dict, body). Values may be double- or single-quoted, plain, folded (>) or literal (|)."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return {}, text
    head, sep, rest = text[4:].partition("\n---\n")
    if not sep:
        if text[4:].endswith("\n---"):
            head, rest = text[4:-4], ""
        else:
            return {}, text
    lines = head.split("\n")
    fm, i = {}, 0
    while i < len(lines):
        m = _KEY.match(lines[i]) if lines[i] and lines[i][0] not in " \t#" else None
        i += 1
        if not m:
            continue
        k, v = m.group(1), (m.group(2) or "").strip()
        cont = []
        while i < len(lines) and (not lines[i].strip() or lines[i][0] in " \t"):
            cont.append(lines[i])
            i += 1
        while cont and not cont[-1].strip():
            cont.pop()
        bm = _BLOCK.match(v)
        fm[k] = _block_scalar(bm.group(1), bm.group(2), cont) if bm else _flow_scalar(v, [c for c in cont if c.strip()])
    return fm, rest.lstrip("\n")


def inside(base, rel):
    """Resolve rel under base; None if it escapes."""
    if not isinstance(rel, str) or not rel or "\x00" in rel:
        return None
    b = Path(base).resolve()
    f = (b / rel).resolve()
    try:
        f.relative_to(b)
    except ValueError:
        return None
    return f


class NotEmptyError(ValueError):
    """The folder holds other files and is not a library: init refuses unless allow_nonempty=True."""


def init(lib, allow_nonempty=False):
    """Create (or complete) a library. Adds only missing files, never overwrites. A folder that already holds other
    files and has no library.json is refused unless allow_nonempty=True, so a wrong pick (Documents, Desktop) writes
    nothing."""
    lib = Path(lib)
    if (not allow_nonempty and lib.is_dir() and not (lib / "library.json").is_file()
            and any(lib.iterdir())):
        raise NotEmptyError(f"{lib} is not a skills library and is not empty")
    (lib / "skills").mkdir(parents=True, exist_ok=True)
    (lib / "context").mkdir(exist_ok=True)
    biz = lib / "context" / "business.md"
    if not biz.exists():
        biz.write_text(BUSINESS_TEMPLATE, encoding="utf-8")
    if not (lib / "library.json").exists():
        (lib / "library.json").write_text(json.dumps(
            {"name": lib.resolve().name, "version": LIB_VERSION, "skills": []}, indent=2) + "\n", encoding="utf-8")
    return lib


def _load_index(lib):
    p = Path(lib) / "library.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"not a library (cannot read {p}): {e}")
    if not isinstance(d, dict):
        raise ValueError("library.json must be an object")
    return d


def _safe_skill_file(root, d):
    """SKILL.md path for skill dir d if d and the file are real (not symlinks) and inside root, else None."""
    try:
        f = d / "SKILL.md"
        if d.is_symlink() or not d.is_dir() or f.is_symlink() or not f.is_file():
            return None
        r = root.resolve()
        f.resolve().relative_to(r)
        if f.resolve().parent.parent != r:
            return None
        return f
    except (OSError, ValueError, RuntimeError):
        return None


def list_skills(lib):
    """Scan skills/ on disk: [{id,name,description}] sorted by id. Symlinked, out-of-library or unreadable
    skills are skipped."""
    out = []
    root = Path(lib) / "skills"
    if not root.is_dir() or root.is_symlink():
        return out
    for d in sorted(root.iterdir()):
        f = _safe_skill_file(root, d)
        if f is None:
            continue
        try:
            fm, _ = parse_frontmatter(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"id": d.name, "name": str(fm.get("name", d.name)).strip(),
                    "description": str(fm.get("description", "")).strip()})
    return out


def write_index(lib):
    d = _load_index(lib)
    d["skills"] = list_skills(lib)
    Path(lib, "library.json").write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return d


def _with_context_section(data):
    text = data.decode("utf-8")
    if "## Business context" not in text:
        text = text.rstrip("\n") + "\n" + CONTEXT_SECTION
    return text.encode("utf-8")


def collect_refs(rdir):
    """[(posix path relative to rdir, bytes)] for every file under rdir, nested folders included.
    Symlinks (file or folder) are refused; every file must resolve inside rdir."""
    rdir = Path(rdir)
    if rdir.is_symlink():
        raise ValueError(f"refusing symlink: {rdir}")
    base = rdir.resolve()
    out = []
    for root, dirs, files in os.walk(rdir, followlinks=False):
        for n in dirs + files:
            if (Path(root) / n).is_symlink():
                raise ValueError(f"refusing symlink: {Path(root) / n}")
        for n in sorted(files):
            p = Path(root) / n
            try:
                p.resolve().relative_to(base)
            except ValueError:
                raise ValueError(f"refusing file outside the references folder: {p}")
            out.append((p.relative_to(rdir).as_posix(), p.read_bytes()))
    return sorted(out)


def add(lib, src, replace=False):
    """Add an assistant.json (or its folder) or a skill folder. Returns the skill id.
    An existing skill with the same id is never touched unless replace=True."""
    from .targets import Ctx
    lib, src = Path(lib), Path(src)
    _load_index(lib)
    if src.is_symlink():
        raise ValueError(f"refusing symlink: {src}")
    is_assistant = (src.is_file() and src.suffix == ".json") or (src.is_dir() and (src / "assistant.json").is_file())
    if is_assistant:
        a, base = model.load(src)
        ctx = Ctx(a, base)
        sid, skill, refs = ctx.slug, ctx.skill, [(n, d) for n, d, _ in ctx.knowledge]
    elif src.is_dir() and (src / "SKILL.md").is_file():
        if (src / "SKILL.md").is_symlink():
            raise ValueError(f"refusing symlink: {src / 'SKILL.md'}")
        skill = (src / "SKILL.md").read_bytes()
        fm, _ = parse_frontmatter(skill.decode("utf-8"))
        sid = slugify(fm.get("name") or src.name)
        refs = collect_refs(src / "references") if (src / "references").is_dir() else []
    else:
        raise ValueError(f"{src} is not an assistant.json, an assistant folder or a skill folder with SKILL.md")
    root = lib / "skills"
    dest = root / sid
    if (dest.exists() or dest.is_symlink()) and not replace:
        raise ValueError(f"a skill with the id '{sid}' already exists in this library; nothing was changed. "
                         "Rename the skill, or pass --replace to overwrite it.")
    if dest.is_symlink():
        raise ValueError(f"refusing to replace a symlink: {dest}")
    tmp = root / f".incoming-{sid}"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    try:
        (tmp / "SKILL.md").write_bytes(_with_context_section(skill))
        for n, d in refs:
            t = inside(tmp / "references", n)
            if t is None:
                raise ValueError(f"unsafe reference path: {n}")
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_bytes(d)
        if dest.exists():
            shutil.rmtree(dest)
        tmp.rename(dest)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)
    write_index(lib)
    return sid


def read_skill(lib, sid):
    """SKILL.md text for a skill id; ValueError if unknown or the id escapes the library."""
    root = inside(lib, "skills")
    if isinstance(sid, str) and (re.search(r"[\\/\x00]", sid) or sid.startswith(".")):
        raise ValueError(f"unknown skill: {sid!r}")
    f = inside(lib, f"skills/{sid}/SKILL.md") if isinstance(sid, str) and sid else None
    if root is None or f is None or f.parent.parent != root or not f.is_file() \
            or _safe_skill_file(Path(lib) / "skills", Path(lib) / "skills" / sid) is None:
        raise ValueError(f"unknown skill: {sid!r}")
    return f.read_text(encoding="utf-8")


def read_business(lib):
    f = inside(lib, "context/business.md")
    if f is None or not f.is_file():
        return None
    return f.read_text(encoding="utf-8")


def search(lib, query):
    q = [w for w in re.split(r"\W+", str(query).lower()) if w]
    res = []
    for s in list_skills(lib):
        try:
            body = parse_frontmatter(read_skill(lib, s["id"]))[1]
        except (ValueError, OSError):
            continue
        hay_head = (s["id"] + " " + s["name"] + " " + s["description"]).lower()
        score = sum(3 * hay_head.count(w) + body.lower().count(w) for w in q)
        if q and score:
            res.append((score, s))
    return [s for _, s in sorted(res, key=lambda t: (-t[0], t[1]["id"]))]


def sync(lib, targets, out):
    """Build every target for every skill into out/<skill-id>/<target>/. Returns file count."""
    from .cli import parse_targets
    from .targets import Ctx
    from .targets.registry import TARGETS
    ts = parse_targets(targets)
    lib, out = Path(lib), Path(out)
    biz = read_business(lib)
    n = 0
    for s in list_skills(lib):
        sdir = lib / "skills" / s["id"]
        text = (sdir / "SKILL.md").read_text(encoding="utf-8")
        fm, body = parse_frontmatter(text)
        refs = collect_refs(sdir / "references") if (sdir / "references").is_dir() else []
        # the original instructions are what precedes the generated lists
        instr, _, tail = body.partition("\n\n## Reference files\n\n")
        if not tail:  # no generated lists: drop only the generated trailing pointer
            instr = body.partition("\n\n## Business context\n")[0] if body.rstrip().endswith(CONTEXT_SECTION.rstrip()) else body
        a = model.blank(s["id"], instr, "chatgpt-gpt")
        a["description"] = s["description"]
        if tail:
            sec = tail.partition("## Conversation starters\n\n")[2].partition("\n## ")[0]
            a["conversation_starters"] = [l[2:].strip() for l in sec.splitlines()
                                          if l.startswith("- ") and l[2:].strip() != "none provided"]
        ctx = Ctx(a, sdir)
        ctx.slug = s["id"]
        ctx.knowledge = [(r, d, "") for r, d in refs]
        if biz is not None:  # never replace the user's own file; use a name that cannot collide
            names = {k[0] for k in ctx.knowledge}
            bn = "business-context.md"
            while bn in names:
                bn = "library-" + bn
            ctx.knowledge.append((bn, biz.encode("utf-8"), "business context for every skill"))
        ctx.skill = text.encode("utf-8")
        (out / s["id"]).mkdir(parents=True, exist_ok=True)
        for t in ts:
            n += len(TARGETS[t].build(ctx, out / s["id"]))
    return n


def register(sub):
    """Register `library init|add|list|sync` on the CLI's subparsers."""
    lp = sub.add_parser("library", help="one skills library for every AI")
    ls = lp.add_subparsers(dest="libcmd", required=True)

    p = ls.add_parser("init", help="create a library folder")
    p.add_argument("dir")
    p.add_argument("--force", action="store_true", help="also set up a folder that already holds other files")
    p.set_defaults(fn=lambda a: print(f"library ready: {init(a.dir, allow_nonempty=a.force)}"))
    p = ls.add_parser("add", help="add an assistant.json or a skill folder as a library skill")
    p.add_argument("dir")
    p.add_argument("source")
    p.add_argument("--replace", action="store_true", help="overwrite an existing skill with the same id")
    p.set_defaults(fn=lambda a: print(f"added skill: {add(a.dir, a.source, replace=a.replace)}"))

    def _list(a):
        _load_index(a.dir)
        for s in list_skills(a.dir):
            print(f"{s['id']}\t{' '.join(s['description'].split())[:80]}")
    p = ls.add_parser("list", help="list skills")
    p.add_argument("dir")
    p.set_defaults(fn=_list)
    p = ls.add_parser("sync", help="build every target for every skill")
    p.add_argument("dir")
    p.add_argument("--targets", default="all")
    p.add_argument("--out", default="dist")
    p.set_defaults(fn=lambda a: print(f"built {sync(a.dir, a.targets, a.out)} files in {a.out}"))
