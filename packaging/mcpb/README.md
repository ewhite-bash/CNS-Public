# MCPB bundles

One-file installs of the two read-only MCP servers in this repo:

- `ai-process-audit-<version>.mcpb`: AI Process Audit
- `assistant-mover-<version>.mcpb`: Assistant Mover (serves one skills library)

Download from the GitHub release and open the file in an app that installs MCPB bundles.

## Requirements

- An app that supports **MCPB manifest 0.4 with the `uv` runtime**, such as a current Claude Desktop.
  The app supplies Python through uv, so you do not need Python installed.
- Windows, macOS or Linux.

## Assistant Mover: picking the library folder

Pick an **empty folder** to start a new library, or a folder Assistant Mover already made (it has `library.json`).
A folder that holds other files is refused and nothing is written to it.

## Build

```bash
packaging/mcpb/build.sh dist/
```

The script validates and packs both bundles with `@anthropic-ai/mcpb@2.1.2` and prints each file's SHA-256.
Publish that exact file, and use that hash as `fileSha256` in the registry `server.json`.
