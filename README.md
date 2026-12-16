# Assistant Mover

[![Assistant Mover MCP server – quality and maintenance score on Glama](https://glama.ai/mcp/servers/ewhite-bash/CNS-Public/badges/score.svg)](https://glama.ai/mcp/servers/ewhite-bash/CNS-Public)

Your AI work, in every AI. One library of skills you own, usable in ChatGPT, Claude, Gemini, Microsoft Copilot,
GitHub Copilot, Cursor, Codex and any chat app.

- **Move** a Custom GPT or a Gemini Gem into skills, with a report of exactly what each move loses.
- **Find the work you repeat** in your ChatGPT or Claude chat history and turn it into skills (offline).
- **Start with 10 ready-made business skills** (estimates and proposals, change orders, job site daily reports,
  bid summaries, SOPs, meeting action items, customer replies, invoice follow-ups, weekly client updates, hiring posts).
- **Keep one library** and send it to every AI: native skills where the plan supports them, paste packs for any
  other chat app, and a local MCP server for developer tools.

Runs on your computer. Nothing is uploaded. No account. MIT licensed. Made by CloudNSite: https://cloudnsite.com

## Install

| Where | How |
|---|---|
| No install | Open `web/index.html` in any browser (works offline). |
| Claude Code | `/plugin marketplace add ewhite-bash/CNS-Public` then `/plugin install assistant-mover@assistant-mover-marketplace` |
| Claude.ai | Customize > Skills > upload a skill folder from `skills/` as a zip |
| ChatGPT | Plugins > Add > Upload plugin archive, choose `assistant-mover-chatgpt-plugin.zip` (build it with `python3 scripts/build_plugin.py --zip dist`) |
| Codex | `codex plugin marketplace add ewhite-bash/CNS-Public` then `codex plugin add assistant-mover@assistant-mover-marketplace` |
| Gemini CLI | `gemini extensions install https://github.com/ewhite-bash/CNS-Public` |
| Claude app, library tools (MCP) | Plugins > Add > Upload plugin, choose `assistant-mover-library-0.1.3.zip` from the [release](https://github.com/ewhite-bash/CNS-Public/releases/tag/v0.1.0) (needs [uv](https://docs.astral.sh/uv/)); your library is the `Assistant Mover Library` folder in your home folder |
| Apps that install MCPB bundles | Open `assistant-mover-0.1.3.mcpb` from the same release and pick an empty folder for the library; also listed in the MCP Registry as `io.github.ewhite-bash/assistant-mover` |
| GitHub Copilot, Cursor | copy folders from `skills/` into `.github/skills/` or `.cursor/skills/` |
| Any other chat app | `python3 -m mover build ... --targets paste`, then paste the pack as the first message |

Where each install path is supported depends on your plan; check your AI's skills or plugins settings.

## Find the work you repeat

```
python3 -m mover history chatgpt-export.zip --out my-repeats
```
Writes `candidates.json`, `REDACTION-REPORT.md` and `DRAFT-SKILLS-PROMPT.md`. Paste the prompt into your own AI
(or use the `draft-skills-from-history` skill) to write the skills. Emails, phone numbers, card and account numbers
and keys are reduced before anything is written; names, addresses and other details can remain, so read the files
before you share them.

## Why now

- OpenAI retires Custom GPTs on 2026-12-11.
- Google moves Gems to skills for Workspace Business and Enterprise no sooner than 2027-03-01.

The vendors' own migrations drop things (OpenAI's "Migrate to plugin" drops custom actions, the selected model,
sharing settings and drafts; Google's auto-migrated Gems become inactive draft skills in the Gemini app only).
This tool keeps your instructions word for word, copies your knowledge files byte for byte, and tells you what is left to rebuild.

## Quick start

No official export exists, so copy your assistant by hand once. `init` writes a capture guide that says where each field is.

```
python3 -m mover init --from-text instructions.txt --out my-assistant
# fill in my-assistant/assistant.json (or run: python3 -m mover new --out my-assistant)
python3 -m mover build my-assistant/assistant.json --targets all --out dist
python3 -m mover report my-assistant/assistant.json --out dist
```

Try the examples: `python3 -m mover build examples/sample-gpt/assistant.json --out dist`.

## Targets

- chatgpt: portable plugin with a local marketplace, plus a Project kit (instructions and knowledge files) for plans without Plugins.
- claude: a Claude.ai skill zip and a Claude Code plugin marketplace.
- gemini: a Gemini app skill, a Gemini CLI extension, and Workspace notes.
- copilot: `.github/skills/<id>/SKILL.md`.
- cursor: `.cursor/skills/<id>/SKILL.md` and a rules file that points to it.
- actions: for any target, an outline of each custom action (`CONNECTOR-OUTLINE.md`). It is an outline only, not a working connector.

## The loss report

`dist/REPORT.md` and `dist/report.json` list, per target, what is kept, changed, lost or needs rebuilding. Each row carries a
checked date and a source link. Anything that could not be verified says "unknown". Fields you left empty are listed as "not provided".

## Use one library in every AI

Keep your skills in one folder you own, then build every format from it or serve it live to any AI that speaks MCP.

```
python3 -m mover library init my-library
python3 -m mover library add my-library my-assistant/assistant.json   # or a skill folder with SKILL.md
python3 -m mover library list my-library
python3 -m mover library sync my-library --targets all --out dist     # dist/<skill>/<target>/...
```

Layout: `skills/<id>/SKILL.md` (+ `references/`), `context/business.md` (your company, tone and terms; every skill
tells the AI to read it, and `sync` ships it as a reference file) and `library.json`.

The MCP server is read-only and local (Python standard library, stdio, no network). It offers the tools `list_skills`,
`get_skill`, `search_skills` and `get_business_context`, and every skill as a prompt. It never reads outside the library folder.

```
python3 -m mover.mcp_server --library /path/to/my-library
```

Run it from the tool's folder, or set `PYTHONPATH` to that folder as below. Replace `/path/to/...` with your real paths.

Claude Desktop (`claude_desktop_config.json`):

```json
{"mcpServers": {"skills-library": {"command": "python3",
  "args": ["-m", "mover.mcp_server", "--library", "/path/to/my-library"],
  "env": {"PYTHONPATH": "/path/to/assistant-mover"}}}}
```

Claude Code:

```
claude mcp add skills-library --env PYTHONPATH=/path/to/assistant-mover -- python3 -m mover.mcp_server --library /path/to/my-library
```

Cursor (`.cursor/mcp.json`):

```json
{"mcpServers": {"skills-library": {"command": "python3",
  "args": ["-m", "mover.mcp_server", "--library", "/path/to/my-library"],
  "env": {"PYTHONPATH": "/path/to/assistant-mover"}}}}
```

VS Code / GitHub Copilot (`.vscode/mcp.json`):

```json
{"servers": {"skills-library": {"type": "stdio", "command": "python3",
  "args": ["-m", "mover.mcp_server", "--library", "/path/to/my-library"],
  "env": {"PYTHONPATH": "/path/to/assistant-mover"}}}}
```

Gemini CLI (`settings.json`):

```json
{"mcpServers": {"skills-library": {"command": "python3",
  "args": ["-m", "mover.mcp_server", "--library", "/path/to/my-library"],
  "env": {"PYTHONPATH": "/path/to/assistant-mover"}}}}
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.skills-library]
command = "python3"
args = ["-m", "mover.mcp_server", "--library", "/path/to/my-library"]
env = { PYTHONPATH = "/path/to/assistant-mover" }
```

Other clients (ChatGPT, Grok, Le Chat, Perplexity, DeepSeek apps): MCP support and config differ by plan and version; check your client's docs.
Config file locations and field names change between versions, so confirm against your client's docs if a snippet does not load.

## Try the MCP server on Glama

The Assistant Mover MCP server is listed on Glama: https://glama.ai/mcp/servers/ewhite-bash/CNS-Public.
There you can browse its tools, check its quality score, and test it online with the
[MCP Inspector](https://glama.ai/mcp/inspector) before you install anything.

## Privacy

Everything runs on your machine. The tool uses only the Python standard library, makes no network calls and uploads nothing.

## Tests

`python3 -m unittest discover -s tests -v` and `python3 scripts/release_check.py`.

License: MIT. Author: CloudNSite LLC.
