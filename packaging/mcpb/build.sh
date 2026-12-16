#!/usr/bin/env bash
# Build the two MCPB bundles from this repo (uv runtime: the host app provides Python; no install needed).
# Usage: packaging/mcpb/build.sh <out-dir>
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"; OUT="${1:?out dir}"; W="$(mktemp -d)"
trap 'rm -rf "$W"' EXIT
mkdir -p "$OUT"
stage() { # name, package dir, module
  local n="$1" src="$2" mod="$3" d="$W/$1"
  mkdir -p "$d/server"
  cp "$ROOT/packaging/mcpb/$n/manifest.json" "$ROOT/packaging/mcpb/$n/pyproject.toml" "$ROOT/LICENSE" "$d/"
  cp -r "$src" "$d/server/"
  find "$d" -name __pycache__ -prune -exec rm -rf {} +
  printf 'import os, sys\nsys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\nfrom %s.mcp_server import main\nsys.exit(main())\n' "$mod" > "$d/server/main.py"
  local v; v=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['version'])" "$d/manifest.json")
  npx -y @anthropic-ai/mcpb validate "$d/manifest.json"
  npx -y @anthropic-ai/mcpb pack "$d" "$OUT/$n-$v.mcpb"
}
stage ai-process-audit "$ROOT/ai-process-audit/cns_ai_process_audit" cns_ai_process_audit
stage assistant-mover "$ROOT/mover" mover
( cd "$OUT" && sha256sum ./*.mcpb )
