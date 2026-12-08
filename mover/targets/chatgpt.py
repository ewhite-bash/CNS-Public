from pathlib import Path

from .. import brand
from . import clip, fresh, listing, put, put_json, put_skill

SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"


def manifest(ctx):
    a = ctx.a
    desc = (a.get("description") or "").strip() or f"{a['name'].strip()}, moved from a {a['source']} as a skill."
    starters = [s for s in a.get("conversation_starters") or [] if s.strip()]
    return {
        "$schema": SCHEMA, "name": ctx.slug, "version": "1.0.0", "description": desc[:4000],
        "author": {"name": brand.AUTHOR},
        "extensions": {"com.openai": {"interface": {
            "displayName": clip(a["name"], 30), "shortDescription": clip(desc, 30),
            "longDescription": desc[:4000], "developerName": brand.AUTHOR[:80], "category": "Productivity",
            "capabilities": [clip(f"Skill: {a['name']}", 120)],
            "defaultPrompt": [clip(s, 128) for s in starters[:3]]}}},
    }


def build(ctx, out):
    root = Path(out) / "chatgpt"
    fresh(root)
    plug = root / "plugins" / ctx.slug
    put_json(plug / "plugin.json", manifest(ctx))
    put_skill(ctx, plug / "skills" / ctx.slug)
    put_json(root / ".agents" / "plugins" / "marketplace.json", {
        "name": f"{ctx.slug}-marketplace",
        "plugins": [{"name": ctx.slug, "source": {"source": "local", "path": f"./plugins/{ctx.slug}"},
                     "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                     "category": "Productivity"}]})
    put(root / "INSTALL.md",
        f"# Install in the ChatGPT desktop app or Codex\n\nMade with {brand.NAME} ({brand.HOMEPAGE}).\n\n"
        "1. Keep this folder somewhere permanent.\n"
        f"2. Codex: `codex plugin marketplace add <this folder>` then `codex plugin add {ctx.slug}@{ctx.slug}-marketplace`.\n"
        "   ChatGPT app: add a local marketplace from this folder if your plan shows Plugins.\n"
        "3. The plugin starts private. Custom actions are not carried; see REPORT.md.\n"
        "No Plugins on your plan? Use the chatgpt-project folder instead.\n")
    kit = Path(out) / "chatgpt-project"
    fresh(kit)
    put(kit / "instructions.txt", ctx.a["instructions"].encode("utf-8"))
    for n, data, _ in ctx.knowledge:
        put(kit / "knowledge" / n, data)
    refs = "\n".join(f"- knowledge/{n}" + (f" - {note}" if note else "") for n, _, note in ctx.knowledge) or "- none"
    starters = "\n".join(f"- {t}" for t in ctx.a.get("conversation_starters") or [] if str(t).strip()) or "- none"
    put(kit / "README.md", "# What is in this kit\n\ninstructions.txt is your instructions, word for word. "
        "The lists below are for you; do not paste them.\n\n## Reference files to upload\n\n" + refs
        + "\n\n## Conversation starters\n\n" + starters + "\n")
    put(kit / "INSTALL.md",
        "# ChatGPT Project kit (Plus and Free)\n\n1. New project in ChatGPT.\n"
        "2. Paste instructions.txt into the project's instructions.\n"
        "3. Upload every file in knowledge/ to the project.\n")
    return listing(out, "chatgpt") + listing(out, "chatgpt-project")
