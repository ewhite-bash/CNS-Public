import json
from pathlib import Path

from .. import brand
from . import clip, fresh, listing, put_json, put_skill, zip_tree


def build(ctx, out):
    root = Path(out) / "claude"
    fresh(root)
    # Claude.ai skill zip: <id>/SKILL.md + references/
    stage = root / "_stage"
    put_skill(ctx, stage)
    zip_tree(stage, root / f"{ctx.slug}.zip", ctx.slug)
    import shutil
    shutil.rmtree(stage)
    # Claude Code plugin marketplace
    cc = root / "claude-code"
    desc = clip((ctx.a.get("description") or "").strip() or f"{ctx.a['name'].strip()}, moved as a skill.", 500)
    put_json(cc / ".claude-plugin" / "marketplace.json", {
        "name": f"{ctx.slug}-marketplace", "owner": {"name": brand.AUTHOR},
        "plugins": [{"name": ctx.slug, "source": "./plugin", "description": desc, "version": "1.0.0"}],
        "description": f"Local marketplace for {ctx.a['name'].strip()}."})
    put_json(cc / "plugin" / ".claude-plugin" / "plugin.json", {
        "name": ctx.slug, "version": "1.0.0", "description": desc, "author": {"name": brand.AUTHOR}})
    put_skill(ctx, cc / "plugin" / "skills" / ctx.slug)
    return listing(out, "claude")
