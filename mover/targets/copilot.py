from pathlib import Path

from . import fresh, listing, put_skill


def build(ctx, out):
    root = Path(out) / "copilot"
    fresh(root)
    put_skill(ctx, root / ".github" / "skills" / ctx.slug)
    return listing(out, "copilot")
