#!/usr/bin/env bash
# Build Claude plugin zips (for the Claude app: Plugins > Add > Upload plugin) from the MCPB bundles.
# Each zip holds .claude-plugin/plugin.json, .mcp.json and the same server the MCPB bundle runs, started with uv.
# Usage: packaging/claude-plugin/build.sh MCPB_DIR OUT_DIR
set -euo pipefail
SRC="${1:?usage: build.sh MCPB_DIR OUT_DIR}"; OUT="${2:?usage: build.sh MCPB_DIR OUT_DIR}"
mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"; W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT
make() { # name bundle description extra-args-json
  local a=("$@"); local name="${a[0]}" pat="${a[1]}" desc="${a[2]}" extra="${a[3]}"
  local d="$W/$name" b; b=$(ls "$SRC"/$pat | tail -1); mkdir -p "$d/.claude-plugin"
  python3 -m zipfile -e "$b" "$d"
  local v; v=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["version"])' "$d/manifest.json"); rm -f "$d/manifest.json"
  python3 - "$d" "$name" "$v" "$desc" "$extra" <<'PY'
import json, sys
d, name, ver, desc, extra = sys.argv[1:]
json.dump({"name": name, "version": ver, "description": desc, "author": {"name": "CloudNSite LLC"},
           "homepage": "https://github.com/ewhite-bash/CNS-Public", "repository": "https://github.com/ewhite-bash/CNS-Public",
           "license": "MIT"}, open(f"{d}/.claude-plugin/plugin.json", "w"), indent=2)
args = ["run", "--directory", "${CLAUDE_PLUGIN_ROOT}", "server/main.py"] + json.loads(extra)
json.dump({"mcpServers": {name: {"type": "stdio", "command": "uv", "args": args}}}, open(f"{d}/.mcp.json", "w"), indent=2)
PY
  (cd "$d" && python3 -c 'import os,zipfile,sys
z=zipfile.ZipFile(sys.argv[1],"w",zipfile.ZIP_DEFLATED)
for r,_,fs in os.walk("."):
    for f in fs:
        p=os.path.join(r,f)[2:]
        if "__pycache__" not in p: z.write(p,p)' "$OUT/$name-$v.zip")
  sha256sum "$OUT/$name-$v.zip"
}
make ai-process-audit "ai-process-audit-*.mcpb" "AI Process Audit: score a business process for AI, hours back, where to start, human checks. Read-only, no network." '[]'
make assistant-mover-library "assistant-mover-*.mcpb" "Assistant Mover library server: list, read and search your skills library (in your home folder, Assistant Mover Library). Read-only, no network." '["--library", "~/Assistant Mover Library"]'
