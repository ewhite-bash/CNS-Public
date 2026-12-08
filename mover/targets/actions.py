"""CONNECTOR-OUTLINE.md from each action's OpenAPI file. An outline, never a connector."""
import json
from pathlib import Path

from ..model import slugify
from . import fresh, put

HEADER = "OUTLINE ONLY - this is not a working connector."
AUTH_NOTE = {
    "none": "The source action declared no authentication.",
    "api_key": "The source action used an API key. Store it as a secret on the connector; never in the tool text.",
    "oauth": "The source action used OAuth. The connector needs its own OAuth app and consent flow; none is carried over.",
}


def endpoints(spec):
    res = []
    for path, item in (spec.get("paths") or {}).items():
        for method, op in (item or {}).items():
            if method.lower() not in ("get", "post", "put", "patch", "delete", "head", "options") or not isinstance(op, dict):
                continue
            m = method.lower()
            name = op.get("operationId") or slugify(f"{m} {path}").replace("-", "_")
            if m in ("get", "head", "options"):
                hints = "readOnly: true, destructive: false"
            elif m == "delete":
                hints = "readOnly: false, destructive: true"
            else:
                hints = "readOnly: false, destructive: unknown (review before use)"
            res.append((name, m.upper(), path, op.get("summary") or op.get("description") or "", hints))
    return res


def build(ctx, out):
    root = Path(out) / "actions"
    fresh(root)
    written = []
    for ac in ctx.a.get("actions") or []:
        f = ctx.base / ac["openapi_file"]
        lines = [f"# Connector outline: {ac['name']}", "", f"> {HEADER}", "",
                 f"Auth: {ac.get('auth') or 'not provided'}. {AUTH_NOTE.get(ac.get('auth'), 'Authentication type not provided.')}",
                 f"Privacy policy URL: {ac.get('privacy_url') or 'not provided'}", ""]
        try:
            if f.suffix.lower() != ".json":
                raise ValueError("YAML is not parsed (stdlib only); convert the file to JSON to list endpoints")
            spec = json.loads(f.read_text(encoding="utf-8"))
            servers = [s.get("url", "") for s in spec.get("servers", []) if isinstance(s, dict)]
            lines += ["Servers: " + (", ".join(servers) or "not provided"), "",
                      "## Proposed MCP tools", "",
                      "| Tool | Method | Path | Hints | Summary |", "|---|---|---|---|---|"]
            for name, m, p, summ, hints in endpoints(spec):
                lines.append(f"| {name} | {m} | {p} | {hints} | {' '.join(summ.split())} |")
        except (OSError, ValueError) as e:
            lines += ["## Proposed MCP tools", "", f"Could not list endpoints: {e}"]
        put(root / slugify(ac["name"]) / "CONNECTOR-OUTLINE.md", "\n".join(lines) + "\n")
        written.append(f"actions/{slugify(ac['name'])}/CONNECTOR-OUTLINE.md")
    return written
