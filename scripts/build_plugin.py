#!/usr/bin/env python3
"""Assemble the installable plugin at the repo root from plugin-skills/ and starter/skills/.

Writes skills/, .claude-plugin/ (Claude Code), plugin.json + .agents/plugins/marketplace.json (ChatGPT/Codex),
gemini-extension.json + GEMINI.md (Gemini CLI). Run after editing any skill; tests check it is in sync.
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mover import brand  # noqa: E402

SLUG = "assistant-mover"
VERSION = "0.1.0"
SHORT = "Your AI skills, in every AI"
DESC = ("Move Custom GPTs and Gemini Gems into skills, find the work you repeat in your chat history, and keep one "
        "skills library that works in ChatGPT, Claude, Gemini, Copilot, Cursor, Codex and any chat app. "
        "Includes 10 ready-to-use business skills. Runs locally; nothing is uploaded.")


def write(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def main():
    skills = ROOT / "skills"
    if skills.exists():
        shutil.rmtree(skills)
    for src in sorted((ROOT / "plugin-skills").iterdir()) + sorted((ROOT / "starter" / "skills").iterdir()):
        if (src / "SKILL.md").exists():
            shutil.copytree(src, skills / src.name)
    write(ROOT / ".claude-plugin" / "plugin.json", {
        "name": SLUG, "version": VERSION, "description": DESC, "author": {"name": brand.AUTHOR},
        "homepage": brand.HOMEPAGE, "repository": "https://github.com/ewhite-bash/CNS-Public", "license": "MIT"})
    write(ROOT / ".claude-plugin" / "marketplace.json", {
        "name": f"{SLUG}-marketplace", "owner": {"name": brand.AUTHOR},
        "description": DESC, "plugins": [{"name": SLUG, "source": "./", "description": DESC, "version": VERSION}]})
    write(ROOT / "plugin.json", {
        "$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
        "name": SLUG, "version": VERSION, "description": DESC, "author": {"name": brand.AUTHOR},
        "extensions": {"com.openai": {"interface": {
            "displayName": brand.NAME[:30], "shortDescription": SHORT[:30], "longDescription": DESC[:4000],
            "developerName": brand.AUTHOR, "category": "Productivity",
            "capabilities": ["Move a Custom GPT or Gem into a skill", "Turn repeated chat work into skills",
                             "Ten ready-to-use business skills", "One skills library for every AI"],
            "defaultPrompt": ["Move my Custom GPT into a skill", "Find the work I repeat and make skills",
                              "Write a job site daily report"]}}}})
    write(ROOT / ".agents" / "plugins" / "marketplace.json", {
        "name": f"{SLUG}-marketplace",
        "plugins": [{"name": SLUG, "source": {"source": "local", "path": "./"},
                     "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                     "category": "Productivity"}]})
    write(ROOT / "gemini-extension.json", {"name": SLUG, "version": VERSION, "description": DESC,
                                           "contextFileName": "GEMINI.md"})
    names = sorted(p.name for p in skills.iterdir())
    (ROOT / "GEMINI.md").write_text(
        f"# {brand.NAME}\n\n{DESC}\n\nSkills in this extension (each in skills/<name>/SKILL.md):\n"
        + "".join(f"- {n}\n" for n in names)
        + "\nWhen a request matches a skill's description, read that SKILL.md and follow it.\n")
    print(f"built {len(names)} skills: {', '.join(names)}")


CHATGPT_FILES = ("plugin.json", "README.md", "LICENSE")
CLAUDE_FILES = (".claude-plugin/plugin.json", ".claude-plugin/marketplace.json", "README.md", "LICENSE")


def _zip(dest, names):
    import zipfile
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            zi = zipfile.ZipInfo(n, (2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, (ROOT / n).read_bytes())


def build_zips(out):
    """Directory-upload zips. ChatGPT's "Upload plugin archive" rejects an archive that also holds a
    marketplace file ("Expected a single plugin archive", checked 2026-12-08), so its zip is the plugin alone."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    skill_files = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "skills").rglob("*") if p.is_file())
    _zip(out / f"{SLUG}-chatgpt-plugin.zip", list(CHATGPT_FILES[:1]) + skill_files + list(CHATGPT_FILES[1:]))
    _zip(out / f"{SLUG}-claude-plugin.zip", list(CLAUDE_FILES[:2]) + skill_files + list(CLAUDE_FILES[2:]))
    return out


if __name__ == "__main__":
    main()
    if "--zip" in sys.argv:
        print("zips in", build_zips(sys.argv[sys.argv.index("--zip") + 1]))
