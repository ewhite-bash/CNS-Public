"""Paste packs: for chat apps with no skills or connector support.

Each pack is plain text the user pastes into the assistant's own instructions box (or the first message).
Instructions are never shortened. When a documented limit is smaller than the text, the pack says so and
points to the upload route instead (attach SKILL.md as a file), so nothing is silently cut.
"""
from pathlib import Path

from . import fresh, listing, put

# (key, label, where to paste, documented character limit or None, source, checked)
ASSISTANTS = [
    ("any-ai", "Any AI chat (first message)", "Paste as the first message of a new chat, then attach the reference files.",
     None, None, "2026-12-08"),
    ("chatgpt-custom-instructions", "ChatGPT custom instructions",
     "Settings > Personalization > Custom instructions. Better: a Project (Projects > New project > Instructions) "
     "and add the reference files to the project.", 1500,
     "https://help.openai.com/en/articles/8096356-custom-instructions-for-chatgpt", "2026-12-08"),
    ("gemini-app", "Gemini app", "Upload SKILL.md as a skill if your account offers skills; otherwise paste as the "
     "first message.", None, None, "2026-12-08"),
    ("microsoft-copilot", "Microsoft 365 Copilot", "Agents > Upload skill (SKILL.md or zip) on plans that offer "
     "skills; otherwise paste as the first message.", None, None, "2026-12-08"),
    ("grok", "Grok", "Paste as the first message, or into a project's instructions if your plan has projects.",
     None, None, "2026-12-08"),
    ("mistral", "Mistral", "Paste into the agent or project instructions, or as the first message.", None, None,
     "2026-12-08"),
    ("perplexity", "Perplexity", "Create a Space and paste into its instructions; add the reference files.",
     None, None, "2026-12-08"),
    ("deepseek", "DeepSeek", "Paste as the first message and attach the reference files.", None, None, "2026-12-08"),
    ("meta-ai", "Meta AI", "Paste as the first message.", None, None, "2026-12-08"),
]


def pack_text(ctx):
    a = ctx.a
    lines = [f"You are working as \"{a['name'].strip()}\".",
             (a.get("description") or "").strip(),
             "",
             "Follow these instructions for the rest of this chat:",
             "-----",
             a["instructions"],
             "-----"]
    if ctx.knowledge:
        lines += ["", "Reference files (attached to this chat): " + ", ".join(n for n, _, _ in ctx.knowledge),
                  "Use them when the instructions refer to them. If they are not attached, ask for them."]
    starters = [s for s in (a.get("conversation_starters") or []) if str(s).strip()]
    if starters:
        lines += ["", "Things I may ask you:"] + [f"- {s}" for s in starters]
    return "\n".join(l for l in lines if l is not None).strip() + "\n"


def build(ctx, out):
    root = Path(out) / "paste"
    fresh(root)
    text = pack_text(ctx)
    n = len(text)
    rows = []
    for key, label, where, limit, src, checked in ASSISTANTS:
        if limit is not None and n > limit:
            status = (f"Too long for this box ({n} characters, limit {limit}). Use the upload or project route "
                      f"above and attach SKILL.md instead; nothing was cut.")
        elif limit is not None:
            status = f"Fits ({n} of {limit} characters)."
        else:
            status = f"{n} characters. No published limit found (checked {checked}); recommended size not verified."
        body = (f"# {label}\n\nWhere: {where}\n\nLength: {status}\n"
                + (f"Source: {src} (checked {checked})\n" if src else "")
                + "\nReview the text before you paste it: it becomes instructions the assistant follows.\n\n"
                + "----- paste below this line -----\n\n" + text)
        put(root / f"{key}.md", body)
        rows.append(f"| {label} | {status} |")
    put(root / "README.md", "# Paste packs\n\nFor chat apps that cannot install skills or connectors.\n\n"
        "| Assistant | Length check |\n|---|---|\n" + "\n".join(rows) + "\n")
    for nme, data, _ in ctx.knowledge:
        put(root / "reference-files" / nme, data)
    return listing(out, "paste")
