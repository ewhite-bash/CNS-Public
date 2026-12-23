"""Read-only MCP server (stdio, newline-delimited JSON-RPC 2.0) that serves a skills library.

Run: python3 -m mover.mcp_server --library <dir>. Only protocol messages go to stdout; logs go to stderr.
"""
import argparse
import json
import sys
from pathlib import Path

from . import brand, library

PROTOCOL = "2025-06-18"
SUPPORTED = ("2025-06-18", "2025-03-26", "2024-11-05")
ANN = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}


class RpcError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def _tool(name, title, desc, props=None, required=()):
    return {"name": name, "title": title, "description": desc, "annotations": dict(ANN),
            "inputSchema": {"type": "object", "properties": props or {}, "required": list(required)}}


TOOLS = [
    _tool("list_skills", "List skills", "List every skill in the library (id, name, description)."),
    _tool("get_skill", "Get a skill", "Return the full SKILL.md of one skill.",
          {"id": {"type": "string", "description": "Skill id from list_skills"}}, ["id"]),
    _tool("search_skills", "Search skills", "Find skills whose name, description or text match a query.",
          {"query": {"type": "string"}}, ["query"]),
    _tool("get_business_context", "Get business context", "Return context/business.md, the company details every skill should follow."),
]


def log(*a):
    print(*a, file=sys.stderr, flush=True)


class Server:
    def __init__(self, lib):
        self.lib = Path(lib).resolve()

    def text(self, s, err=False):
        r = {"content": [{"type": "text", "text": s}]}
        if err:
            r["isError"] = True
        return r

    def call_tool(self, name, args):
        if not isinstance(args, dict):
            raise RpcError(-32602, "arguments must be an object")
        if name == "list_skills":
            return self.text(json.dumps(library.list_skills(self.lib), indent=2, ensure_ascii=False))
        if name == "get_skill":
            sid = args.get("id")
            if not isinstance(sid, str) or not sid:
                raise RpcError(-32602, "id (string) is required")
            try:
                return self.text(library.read_skill(self.lib, sid))
            except ValueError as e:
                return self.text(str(e), err=True)
        if name == "search_skills":
            q = args.get("query")
            if not isinstance(q, str):
                raise RpcError(-32602, "query (string) is required")
            return self.text(json.dumps(library.search(self.lib, q), indent=2, ensure_ascii=False))
        if name == "get_business_context":
            b = library.read_business(self.lib)
            return self.text(b) if b is not None else self.text("No business context file in this library.", err=True)
        raise RpcError(-32602, f"unknown tool: {name}")

    def prompts(self):
        return [{"name": s["id"], "title": s["name"], "description": s["description"],
                 "arguments": [{"name": "input", "description": "What you want the skill to work on", "required": False}]}
                for s in library.list_skills(self.lib)]

    def get_prompt(self, name, args):
        if not isinstance(name, str):
            raise RpcError(-32602, "name is required")
        if args is not None and not isinstance(args, dict):
            raise RpcError(-32602, "arguments must be an object")
        try:
            body = library.parse_frontmatter(library.read_skill(self.lib, name))[1]
        except ValueError:
            raise RpcError(-32602, f"unknown prompt: {name}")
        inp = (args or {}).get("input")
        text = body + (f"\n\n---\nInput:\n{inp}\n" if isinstance(inp, str) and inp else "")
        return {"description": name, "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}

    def handle(self, method, params):
        if method == "initialize":
            v = params.get("protocolVersion")
            return {"protocolVersion": v if v in SUPPORTED else PROTOCOL,
                    "capabilities": {"tools": {"listChanged": False}, "prompts": {"listChanged": False}},
                    "serverInfo": {"name": brand.NAME, "version": "0.1.0"}}
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            if not isinstance(params.get("name"), str):
                raise RpcError(-32602, "name is required")
            return self.call_tool(params["name"], params.get("arguments", {}))
        if method == "prompts/list":
            return {"prompts": self.prompts()}
        if method == "prompts/get":
            return self.get_prompt(params.get("name"), params.get("arguments"))
        raise RpcError(-32601, f"method not found: {method}")

    def process(self, line):
        """One input line -> reply dict or None."""
        try:
            msg = json.loads(line)
        except ValueError:
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        if not isinstance(msg, dict) or not isinstance(msg.get("method"), str):
            if isinstance(msg, dict) and ("result" in msg or "error" in msg):
                return None  # a response to us; we send no requests
            return {"jsonrpc": "2.0", "id": msg.get("id") if isinstance(msg, dict) else None,
                    "error": {"code": -32600, "message": "invalid request"}}
        has_id = "id" in msg
        params = msg.get("params", {})
        try:
            if not isinstance(params, dict):
                raise RpcError(-32602, "params must be an object")
            if msg["method"].startswith("notifications/"):
                return None
            result = self.handle(msg["method"], params)
        except RpcError as e:
            return {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": e.code, "message": e.message}} if has_id else None
        except Exception as e:  # never crash the loop
            log("internal error:", repr(e))
            return {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32603, "message": "internal error"}} if has_id else None
        return {"jsonrpc": "2.0", "id": msg["id"], "result": result} if has_id else None


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mover.mcp_server")
    ap.add_argument("--library", required=True)
    ap.add_argument("--http", type=int, metavar="PORT", help="serve MCP over streamable HTTP on PORT instead of stdio")
    ap.add_argument("--host", default="127.0.0.1", help="HTTP bind address (default 127.0.0.1)")
    ap.add_argument("--allow-origin", action="append", default=[], metavar="URL",
                    help="extra browser Origin allowed to call the HTTP server (repeatable)")
    args = ap.parse_args(argv)
    lib = Path(args.library).expanduser()
    if not (lib / "library.json").is_file():
        # Only a missing or empty folder is set up as a new library (adds files, never overwrites). A folder that
        # already holds other files (Documents, Desktop) is refused, so picking the wrong folder writes nothing.
        if lib.exists() and not lib.is_dir():
            log(f"error: {lib} is a file, not a folder. Pick an empty folder for your skills library.")
            return 1
        try:
            library.init(lib)
        except library.NotEmptyError:
            log(f"error: {lib} is not a skills library and is not empty. Pick an empty folder, or a folder "
                f"made by Assistant Mover (it has library.json).")
            return 1
        except OSError as e:
            log(f"error: could not set up a skills library in {lib}: {e}")
            return 1
        log(f"set up a new skills library in {lib}")
    args.library = str(lib)
    srv = Server(args.library)
    log(f"{brand.NAME} MCP server ready, library {srv.lib}")
    if args.http:
        from . import mcp_http
        return mcp_http.serve(srv.process, brand.NAME, args.host, args.http,
                              mcp_http.DEFAULT_ORIGINS + tuple(args.allow_origin))
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        r = srv.process(line)
        if r is not None:
            sys.stdout.write(json.dumps(r, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
