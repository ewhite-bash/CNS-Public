from pathlib import Path

from . import fresh, listing, put, put_skill
from ..skill import yq


def build(ctx, out):
    root = Path(out) / "cursor"
    fresh(root)
    put_skill(ctx, root / ".cursor" / "skills" / ctx.slug)
    put(root / ".cursor" / "rules" / f"{ctx.slug}.mdc",
        f"---\ndescription: {yq('Points to the ' + ctx.a['name'].strip() + ' skill')}\nalwaysApply: false\n---\n\n"
        f"When the task matches this assistant, read and follow .cursor/skills/{ctx.slug}/SKILL.md.\n")
    return listing(out, "cursor")
