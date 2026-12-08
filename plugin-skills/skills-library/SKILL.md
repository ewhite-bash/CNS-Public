---
name: "skills-library"
description: "Keep one library of a business's AI skills and business context that works in ChatGPT, Claude, Gemini, Copilot, Cursor, Codex and any chat app. Use when the user asks to organize their prompts or skills, use the same skills in another AI, set up their business context, or install their skills somewhere new."
---

# One skills library, every AI

## Layout
- `skills/<name>/SKILL.md` and `skills/<name>/references/` for each skill.
- `context/business.md`: company, services, service area, tone, standard terms, signature. Every skill reads it.
- `library.json`: the index.

## Steps
1. If `context/business.md` is missing or has [placeholders], ask the user for each item, one at a time,
   and fill it in. Never invent business facts.
2. To add a skill: save it in `skills/<name>/`, check the frontmatter (quoted name and description,
   "Use when ..." present), and add it to `library.json`.
3. To use the library in another AI:
   - With the open-source tool: `python3 -m mover library sync <library> --targets all --out dist/`.
   - Claude: upload each skill folder as a zip (Customize > Skills). ChatGPT: install the plugin or use a
     Project with the skill text and files. Gemini, Microsoft Copilot, GitHub Copilot, Cursor, Codex: use
     their skills folder or upload where the plan offers skills. Other chat apps: paste the skill text as
     the first message.
   - Developer tools that support MCP can read the library live: `python3 -m mover.mcp_server --library <library>`.

## Checks
- Each skill has a quoted name that matches its folder and a description under 1024 characters.
- No skill contains passwords, keys or customer personal data.

## Approval
Show the user any change to their library before saving it.
