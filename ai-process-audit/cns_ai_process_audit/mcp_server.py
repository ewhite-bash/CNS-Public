"""Read-only MCP server (stdio, newline-delimited JSON-RPC 2.0). No network, no file writes, nothing stored.

Run: cns-ai-process-audit-mcp   (or python3 -m cns_ai_process_audit.mcp_server)
"""
import json
import sys

from . import __version__, questions, scoring, report

PROTOCOL = "2025-06-18"
SUPPORTED = ("2025-06-18", "2025-03-26", "2024-11-05")
ANN = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
ANS = {"type": "object", "description": "Answers so far: question id -> option value (or a list of values for multi-pick questions).",
       "additionalProperties": True}


def _tool(name, title, desc, props=None, required=()):
    return {"name": name, "title": title, "description": desc, "annotations": dict(ANN),
            "inputSchema": {"type": "object", "properties": props or {}, "required": list(required)}}


TOOLS = [
    _tool("get_audit_questions", "Get the next audit questions",
          "Return the audit questions still unanswered, in order, with their allowed option values. Pass the answers so far (empty to start). Branching depends on the first answer.",
          {"answers": ANS}),
    _tool("score_audit", "Score the audit",
          "Return the structured result for the answers given: hours and dollars estimate, three places AI can help, first workflow, human review points, data check, foundations.",
          {"answers": ANS}, ["answers"]),
    _tool("get_audit_report", "Get the audit report",
          "Return the written markdown report for the answers given. Works on partial answers and says what is missing.",
          {"answers": ANS}, ["answers"]),
]


class RpcError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def _text(obj, err=False):
    s = obj if isinstance(obj, str) else json.dumps(obj, indent=2, ensure_ascii=False)
    r = {"content": [{"type": "text", "text": s}]}
    if err:
        r["isError"] = True
    return r


def call_tool(name, args):
    if not isinstance(args, dict):
        raise RpcError(-32602, "arguments must be an object")
    if name not in {t["name"] for t in TOOLS}:
        raise RpcError(-32602, "unknown tool: %s" % name)
    answers = args.get("answers", {})
    if name != "get_audit_questions" and "answers" not in args:
        raise RpcError(-32602, "answers (object) is required")
    problems = questions.validate(answers)
    if problems:
        return _text({"problems": problems}, err=True)
    if name == "get_audit_questions":
        return _text({"questions": questions.next_questions(questions.prune(answers))})
    if name == "score_audit":
        return _text(scoring.score(answers))
    return _text(report.markdown(answers))


def handle(method, params):
    if method == "initialize":
        v = params.get("protocolVersion")
        return {"protocolVersion": v if v in SUPPORTED else PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "cloudnsite-ai-process-audit", "version": __version__}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        if not isinstance(params.get("name"), str):
            raise RpcError(-32602, "name is required")
        return call_tool(params["name"], params.get("arguments", {}))
    raise RpcError(-32601, "method not found: %s" % method)


def process(line):
    try:
        msg = json.loads(line)
    except ValueError:
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
    if not isinstance(msg, dict) or not isinstance(msg.get("method"), str):
        if isinstance(msg, dict) and ("result" in msg or "error" in msg):
            return None
        return {"jsonrpc": "2.0", "id": msg.get("id") if isinstance(msg, dict) else None,
                "error": {"code": -32600, "message": "invalid request"}}
    has_id = "id" in msg
    params = msg.get("params", {})
    try:
        if not isinstance(params, dict):
            raise RpcError(-32602, "params must be an object")
        if msg["method"].startswith("notifications/"):
            return None
        result = handle(msg["method"], params)
    except RpcError as e:
        return {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": e.code, "message": e.message}} if has_id else None
    except Exception as e:  # never crash the loop
        print("internal error:", repr(e), file=sys.stderr, flush=True)
        return {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32603, "message": "internal error"}} if has_id else None
    return {"jsonrpc": "2.0", "id": msg["id"], "result": result} if has_id else None


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="cloudnsite-ai-process-audit-mcp")
    ap.add_argument("--http", type=int, metavar="PORT", help="serve MCP over streamable HTTP on PORT instead of stdio")
    ap.add_argument("--host", default="127.0.0.1", help="HTTP bind address (default 127.0.0.1)")
    ap.add_argument("--allow-origin", action="append", default=[], metavar="URL",
                    help="extra browser Origin allowed to call the HTTP server (repeatable)")
    args = ap.parse_args(argv)
    if args.http:
        from . import mcp_http
        return mcp_http.serve(process, "cloudnsite-ai-process-audit", args.host, args.http,
                              mcp_http.DEFAULT_ORIGINS + tuple(args.allow_origin))
    print("cloudnsite-ai-process-audit MCP server ready", file=sys.stderr, flush=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        r = process(line)
        if r is not None:
            sys.stdout.write(json.dumps(r, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
