from pathlib import Path

from .. import brand
from . import clip, fresh, listing, put, put_json, put_skill


def build(ctx, out):
    root = Path(out) / "gemini"
    fresh(root)
    put_skill(ctx, root / "gemini-app-skill" / ctx.slug)
    ext = root / "gemini-cli-extension"
    put_json(ext / "gemini-extension.json", {
        "name": ctx.slug, "version": "1.0.0",
        "description": clip((ctx.a.get("description") or "").strip() or f"{ctx.a['name'].strip()}, moved as a skill.", 500),
        "contextFileName": "GEMINI.md"})
    put(ext / "GEMINI.md", ctx.a["instructions"].encode("utf-8"))
    put_skill(ctx, ext / "skills" / ctx.slug)
    put(root / "WORKSPACE-NOTES.md",
        f"# Workspace notes (made with {brand.NAME})\n\n"
        "- Skills made here work in the Gemini app. They do not reach Gmail, Docs, Drive or Chat.\n"
        "- Google's own auto-migration also covers the Gemini app only; migrated Gems become inactive draft skills "
        "until you activate them.\n"
        "- Workspace Studio steps that use \"Ask a Gem\" must be replaced by hand. Rebuild steps:\n"
        "  1. Open each Studio flow and list the steps that call a Gem.\n"
        "  2. Replace each one with a step that does the same job another way (your instructions are in SKILL.md).\n"
        "  3. Run the flow once and compare the result with the old one.\n"
        "- Gemini Enterprise: not covered by the app skill. Check Google's page linked in REPORT.md.\n")
    return listing(out, "gemini")
