# Claude plugin zips

For the Claude app on desktop: **Plugins > Add > Upload plugin**, then pick the zip.

- `ai-process-audit-<version>.zip`: AI Process Audit tools
- `assistant-mover-library-<version>.zip`: Assistant Mover library tools; the library lives in your home folder, in `Assistant Mover Library` (set up on first run)

Each zip runs the same server as the MCPB bundle. It needs [uv](https://docs.astral.sh/uv/) on your PATH;
uv fetches Python the first time. The app shows a notice that the plugin runs a local process.

Tested 2026-12-16 on Windows (Claude app 19.9903.1): both uploaded, both servers started, and a chat called
`get_audit_questions` and `get_business_context`.

## Build

```bash
packaging/mcpb/build.sh dist/
packaging/claude-plugin/build.sh dist/ dist/
```
