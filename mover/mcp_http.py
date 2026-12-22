"""Streamable HTTP transport for the MCP servers (MCP spec 2025-06-18), standard library only.

ChatGPT apps, Claude custom connectors and other remote MCP clients need a server at an HTTPS URL; the stdio servers
cannot be reached that way. This wraps any `process(line) -> reply | None` function (the same one the stdio loop uses),
so the tools behave exactly the same over both transports.

POST /mcp   one JSON-RPC message (or a list): JSON reply, or 202 with no body when there is nothing to answer.
GET  /mcp   405 (this server sends no server-initiated messages).
GET  /health  "ok".
Read-only: no files are written and nothing a client sends is stored or logged (only method names and sizes).
Put TLS in front (a reverse proxy or a tunnel); this listens on plain HTTP, on 127.0.0.1 by default.
"""
import json
import sys
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 1_000_000


def make_handler(process, name, allowed_origins=()):
    class H(BaseHTTPRequestHandler):
        server_version = name
        sys_version = ""

        def log_message(self, fmt, *args):  # no request bodies or client data in logs
            print("%s %s" % (self.command, self.path.split("?")[0]), file=sys.stderr, flush=True)

        def _send(self, code, body=b"", ctype="application/json", extra=None):
            self.send_response(code)
            if body:
                self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _origin_ok(self):
            o = self.headers.get("Origin")
            return not o or not allowed_origins or o in allowed_origins

        def do_GET(self):
            p = self.path.split("?")[0]
            if p == "/health":
                return self._send(200, b"ok", "text/plain")
            if p == "/mcp":
                return self._send(405, extra={"Allow": "POST"})
            return self._send(404)

        def do_DELETE(self):
            return self._send(405, extra={"Allow": "POST"})

        def do_POST(self):
            if self.path.split("?")[0] != "/mcp":
                return self._send(404)
            if not self._origin_ok():
                return self._send(403)
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0 or n > MAX_BODY:
                return self._send(413)
            raw = self.rfile.read(n).decode("utf-8", "replace")
            try:
                msg = json.loads(raw)
            except ValueError:
                return self._send(400, json.dumps({"jsonrpc": "2.0", "id": None,
                                                   "error": {"code": -32700, "message": "parse error"}}).encode())
            msgs = msg if isinstance(msg, list) else [msg]
            replies = [r for r in (process(json.dumps(m)) for m in msgs) if r is not None]
            extra = {}
            if any(isinstance(m, dict) and m.get("method") == "initialize" for m in msgs):
                extra["Mcp-Session-Id"] = uuid.uuid4().hex   # stateless: issued for clients that expect one
            if not replies:
                return self._send(202, extra=extra)
            out = replies if isinstance(msg, list) else replies[0]
            return self._send(200, json.dumps(out, ensure_ascii=False).encode("utf-8"), extra=extra)

    return H


def serve(process, name, host="127.0.0.1", port=8000, allowed_origins=()):
    httpd = ThreadingHTTPServer((host, port), make_handler(process, name, allowed_origins))
    print("%s MCP over HTTP on http://%s:%d/mcp" % (name, host, port), file=sys.stderr, flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
