"""Target builders. Each build(ctx, out) writes files under out and returns the relative paths written."""
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

from ..model import knowledge as read_knowledge, slugify
from ..skill import skill_md


class Ctx:
    def __init__(self, a, base):
        self.a, self.base = a, base
        self.slug = slugify(a["name"])
        self.knowledge = read_knowledge(a, base)
        self.skill = skill_md(a, self.knowledge)


def put(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


def put_json(path, obj):
    put(path, json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def put_skill(ctx, root):
    """root/SKILL.md plus root/references/<files byte-for-byte>."""
    put(Path(root) / "SKILL.md", ctx.skill)
    for n, data, _ in ctx.knowledge:
        put(Path(root) / "references" / n, data)


MARKER = ".mover-output"


def fresh(path):
    """Clear and recreate an output folder, but only one this tool made (it holds MARKER).
    A non-empty folder without the marker is somebody's files: stop instead of deleting them."""
    p = Path(path)
    if p.is_symlink():
        raise ValueError(f"refusing to use {p}: it is a symlink")
    if p.exists():
        if not p.is_dir():
            raise ValueError(f"{p} exists and is not a folder; choose another --out")
        if (p / MARKER).is_file():
            shutil.rmtree(p)
        elif any(p.iterdir()):
            raise ValueError(f"{p} already exists and was not created by this tool (no {MARKER} marker); "
                             "choose an empty or new --out folder, or move your files out first")
        else:
            shutil.rmtree(p)
    p.mkdir(parents=True)
    (p / MARKER).write_text("created by mover; safe to clear and rebuild\n", encoding="utf-8")


def clip(s, n):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "."


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def zip_tree(src, dest, arc_root):
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(Path(src).rglob("*")):
            if p.is_file():
                rel = p.relative_to(src).as_posix()
                zi = zipfile.ZipInfo(f"{arc_root}/{rel}" if arc_root else rel, (2026, 1, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = 0o644 << 16
                z.writestr(zi, p.read_bytes())


def listing(out, sub):
    root = Path(out) / sub
    return sorted(str(p.relative_to(out)) for p in root.rglob("*") if p.is_file() and p.name != MARKER)
