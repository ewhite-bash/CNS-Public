# AI Process Audit

<!-- mcp-name: io.github.ewhite-bash/ai-process-audit -->
mcp-name: io.github.ewhite-bash/ai-process-audit

Audit one business process for AI in about ten questions. You get an estimate of hours and dollars that could come back, three places AI can help, the first workflow to start with, where a person should check the work, a data-risk check for healthcare, legal and finance, and a note on whether your systems are ready.

Free, open source (MIT), from [CloudNSite](https://cloudnsite.com). It runs on your machine: no network calls, nothing stored or sent. The MCP server reads and writes no files; the command line reads only the answers file you name. The numbers are planning estimates from your own answers, not a promise.

## Use it with an AI assistant (MCP server)

One-file installs, from the [release](https://github.com/ewhite-bash/CNS-Public/releases/tag/ai-process-audit-v0.1.0):

| Where | How |
|---|---|
| Claude app (desktop) | Plugins > Add > Upload plugin, choose `ai-process-audit-0.1.3.zip`. Needs [uv](https://docs.astral.sh/uv/) installed. |
| Apps that install MCPB bundles | Open `ai-process-audit-0.1.3.mcpb`. The app supplies Python. |
| MCP Registry | Listed as `io.github.ewhite-bash/ai-process-audit`. |
| PyPI | `pip install cloudnsite-ai-process-audit` or `uvx --from cloudnsite-ai-process-audit cns-ai-process-audit-mcp`. |

Or add it to your client's MCP config (Claude Code, Cursor, Gemini CLI, Codex, VS Code) and let uv fetch it:

```json
{ "mcpServers": { "ai-process-audit": { "command": "uvx",
  "args": ["--from", "cloudnsite-ai-process-audit", "cns-ai-process-audit-mcp"] } } }
```

Without uv: `pip install cloudnsite-ai-process-audit` ([PyPI](https://pypi.org/project/cloudnsite-ai-process-audit/)) puts the
`cns-ai-process-audit-mcp` command on your path; then use `{"command": "cns-ai-process-audit-mcp"}`.

Tools, all read-only:

| Tool | What it does |
|---|---|
| `get_audit_questions` | The questions still unanswered, in order, with allowed answers. Branching follows your first answer. |
| `score_audit` | Structured result: hours and dollars estimate, opportunities, first workflow, review points, data check. |
| `get_audit_report` | The written markdown report. Works on partial answers and says what is missing. |

Then ask your assistant: "Run an AI process audit on how we handle invoicing."

## Use it from the command line

```
cns-ai-process-audit questions
cns-ai-process-audit report answers.json
```

`answers.json` maps a question id to an option value, for example `{"path": "ops", "o_workflow": ["billing"], "o_hours": "10to20", "o_cost": "25to50"}`.

## Skill

`skills/ai-process-audit/SKILL.md` in the repository is the same audit as a plain skill for ChatGPT, Claude, Gemini, Copilot and Cursor: it interviews you one question at a time and writes the report, with or without the server.

## About the numbers

Hours back come from ranges for how much repeat work you report and how many workflows you pick. Dollars a year is hours (midpoint) x 52 x your hourly cost (or an assumed $40 an hour, labeled when used). The same method runs on the free [AI Readiness Mini Assessment](https://cloudnsite.com/mini-assessment), which also gives a matched next step.

## Develop

```
python3 -I tests/test_audit.py
```

Standard library only. MIT license. Privacy: nothing leaves your machine; this package has no telemetry.
