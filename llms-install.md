# Install notes for AI agents (Cline and similar)

This repository has two read-only, local MCP servers (stdio, no network, no API keys). Both need
[uv](https://docs.astral.sh/uv/) (uv fetches Python 3.10+ itself).

## AI Process Audit

Tools: `get_audit_questions`, `score_audit`, `get_audit_report`.

```json
{
  "mcpServers": {
    "ai-process-audit": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/ewhite-bash/CNS-Public#subdirectory=ai-process-audit", "cns-ai-process-audit-mcp"]
    }
  }
}
```

## Assistant Mover skills library

Tools: `list_skills`, `get_skill`, `search_skills`, `get_business_context`. It serves one skills library folder.
Use a missing or EMPTY folder (it is set up on first run) or a folder Assistant Mover made (it has `library.json`).
A folder that holds other files is refused and nothing is written to it.

1. Clone: `git clone https://github.com/ewhite-bash/CNS-Public` and note the full path of the clone.
2. Add, with `/full/path/to/CNS-Public` replaced by that path (clients do not expand `~` there; the library path may use `~`):

```json
{
  "mcpServers": {
    "assistant-mover": {
      "command": "uv",
      "args": ["run", "--directory", "/full/path/to/CNS-Public", "python", "-m", "mover.mcp_server", "--library", "~/Assistant Mover Library"]
    }
  }
}
```

Check: call `list_skills` (an empty list on a new library) or `get_audit_questions`.
