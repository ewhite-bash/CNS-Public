"""Loss table. Every row: checked date + source URL. Unknown facts are marked "unknown", never guessed."""
from .brand import HOMEPAGE

CHECKED = "2026-12-08"
OPENAI_FAQ = "https://help.openai.com/en/articles/20001519-custom-gpt-retirement-and-migration-faq"
GOOGLE_SKILLS = "https://knowledge.workspace.google.com/admin/generative-ai/gemini-app/about-the-transition-to-skills?hl=en"
STATUSES = ("kept", "changed", "lost", "needs-rebuild", "unknown")
TARGET_NAMES = ("chatgpt", "claude", "gemini", "copilot", "cursor", "paste")

DATES = {
    "chatgpt-gpt": f"Custom GPTs retire 2026-12-11 (OpenAI; source {OPENAI_FAQ}, read 2026-12-07).",
    "gemini-gem": "Gemini Gems to skills for Business/Enterprise: no sooner than 2027-03-01 (Google).",
}


def _row(feature, status, note, source=HOMEPAGE):
    assert status in STATUSES
    return {"feature": feature, "status": status, "note": note, "checked": CHECKED, "source": source}


def _common(target):
    rows = {
        "instructions": _row("instructions", "kept", "Text is placed verbatim in the SKILL.md body."),
        "knowledge_files": _row("knowledge_files", "changed",
                                "Files are copied byte-for-byte into the skill's references/ folder and listed in SKILL.md."),
        "conversation_starters": _row("conversation_starters", "changed",
                                      "Listed in SKILL.md and used to word the skill description."),
        "model": _row("model", "lost", "The selected model is not carried; the target picks its own."),
        "shared": _row("shared", "lost", "Sharing settings are not carried; re-share on the target."),
        "has_unpublished_draft": _row("has_unpublished_draft", "lost", "Unpublished edits are not in the source you copied."),
        "actions": _row("actions", "needs-rebuild",
                        "Only an outline of the endpoints is written (actions/<name>/CONNECTOR-OUTLINE.md); no working connector."),
    }
    for c in ("web_search", "image_generation", "code_execution", "canvas"):
        rows[c] = _row(c, "lost", "A SKILL.md carries text, not capability toggles. Whether the target offers an "
                                  "equivalent: unknown (not checked).")
    return rows


def _rows():
    t = {name: _common(name) for name in TARGET_NAMES}
    t["chatgpt"]["conversation_starters"] = _row(
        "conversation_starters", "changed", "First 3 become the plugin's defaultPrompt; all are listed in SKILL.md.")
    t["chatgpt"]["shared"] = _row("shared", "lost", "The plugin starts private; share it again.", OPENAI_FAQ)
    t["gemini"]["shared"] = _row("shared", "lost", "Skills made here are not shared; Google's own migration also changes "
                                 "who can use them.", GOOGLE_SKILLS)
    return t


TARGET_ROWS = _rows()

# What each target cannot be verified to accept. Listed as "unknown" in the report.
UNKNOWNS = {
    "chatgpt": ["Which ChatGPT plans show Plugins: unknown", "Maximum reference files per skill: unknown"],
    "claude": ["Maximum size of a skill zip: unknown", "Maximum reference files per skill: unknown"],
    "gemini": ["Maximum reference files per skill: unknown", "Gemini Enterprise support for app skills: unknown"],
    "copilot": ["Which Copilot clients read .github/skills: unknown"],
    "cursor": ["Which Cursor versions read .cursor/skills: unknown"],
    "paste": ["Instruction-box size limits of most chat apps: unknown (only ChatGPT custom instructions has a cited limit)"],
}

VENDOR = {
    "chatgpt-gpt": {
        "title": "OpenAI's own 'Migrate to plugin'",
        "source": OPENAI_FAQ,
        "rows": [
            _row("instructions", "kept", "Become a skill.", OPENAI_FAQ),
            _row("knowledge_files", "kept", "Become reference files.", OPENAI_FAQ),
            _row("connected_apps", "kept", "Kept.", OPENAI_FAQ),
            _row("actions", "lost", "Custom actions are dropped.", OPENAI_FAQ),
            _row("model", "lost", "Selected model is dropped.", OPENAI_FAQ),
            _row("shared", "lost", "Public sharing settings are dropped; the plugin starts private.", OPENAI_FAQ),
            _row("has_unpublished_draft", "lost", "Drafts and unpublished edits are dropped.", OPENAI_FAQ),
            _row("conversation_starters", "unknown", "Not mentioned on the page.", OPENAI_FAQ),
        ],
    },
    "gemini-gem": {
        "title": "Google's auto-migration of Gems to skills",
        "source": GOOGLE_SKILLS,
        "rows": [
            _row("scope", "changed", "Migrated Gems become inactive draft skills in the Gemini app only; you must activate them.", GOOGLE_SKILLS),
            _row("workspace_apps", "lost", "Not available in Gmail, Docs, Drive or Chat, nor in Gemini Enterprise.", GOOGLE_SKILLS),
            _row("studio_steps", "needs-rebuild", "'Ask a Gem' Workspace Studio steps must be replaced.", GOOGLE_SKILLS),
            _row("format", "changed", "Skills use SKILL.md.", GOOGLE_SKILLS),
            _row("timing", "unknown", "Business/Enterprise: no sooner than 2027-03-01.", GOOGLE_SKILLS),
        ],
    },
}

LIMITS = [
    {"platform": "chatgpt-gpt", "item": "GPT instructions", "value": 8000, "unit": "characters",
     "checked": CHECKED, "source": None, "note": "unverified: figure from this tool's spec; no OpenAI page confirms it."},
    {"platform": "any", "item": "Knowledge files: count", "value": "unknown", "unit": "files",
     "checked": CHECKED, "source": HOMEPAGE, "note": "Not documented in the sources checked."},
    {"platform": "any", "item": "Knowledge files: size", "value": "unknown", "unit": "bytes",
     "checked": CHECKED, "source": HOMEPAGE, "note": "Not documented in the sources checked."},
    {"platform": "skill", "item": "SKILL.md name", "value": 64, "unit": "characters",
     "checked": CHECKED, "source": HOMEPAGE, "note": "Enforced by this tool."},
    {"platform": "skill", "item": "SKILL.md description", "value": 1024, "unit": "characters",
     "checked": CHECKED, "source": HOMEPAGE, "note": "Enforced by this tool."},
]
