"""Streamable HTTP transport (extends the pattern of the other CloudNSite MCP servers) plus the OAuth routes.

Kept from the original: 1 MB body cap, 32-connection cap, 15 s timeout, Origin allow-list, 411 on chunked, 400 on empty
batch, no-store, no request bodies in logs. Added: bearer check on /mcp, OAuth routes, security headers on pages.
"""
import json
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from . import tokens

MAX_BODY, MAX_CONCURRENT = 1_000_000, 32
PAGE_HEADERS = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
                "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"}


def make_handler(app):
    """app: object with .cfg, .oauth, .plugin, .db, .keys, .uid(email)"""
    slots = threading.BoundedSemaphore(MAX_CONCURRENT)

    class H(BaseHTTPRequestHandler):
        server_version = "CloudNSite"
        sys_version = ""
        timeout = 15

        def log_message(self, fmt, *args):
            print("%s %s" % (self.command, self.path.split("?")[0]), file=sys.stderr, flush=True)

        def _send(self, code, body=b"", ctype="application/json", extra=None):
            self.send_response(code)
            if body:
                self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _out(self, triple):
            code, hdrs, body = triple
            hdrs = dict(hdrs)
            ct = hdrs.pop("Content-Type", "application/json")
            if ct.startswith("text/html"):
                hdrs.update(PAGE_HEADERS)
            return self._send(code, body, ct, hdrs)

        def _ip(self):
            if app.cfg["trusted_proxy"]:
                xff = self.headers.get("X-Forwarded-For", "")
                if xff.strip():
                    return xff.split(",")[-1].strip()[:64]   # the address our own proxy appended
            return self.client_address[0]

        def _origin_ok(self):
            o = self.headers.get("Origin")
            return not o or o in app.cfg["allowed_origins"]

        def _body(self):
            if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
                self._send(411)
                return None
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0 or n > MAX_BODY:
                self._send(413)
                return None
            return self.rfile.read(n)

        def do_GET(self):
            p, _, qs = self.path.partition("?")
            o = app.oauth
            if p == "/health":
                return self._send(200, b"ok", "text/plain")
            if p == "/mcp":
                return self._send(405, extra={"Allow": "POST"})
            if p in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
                return self._out(o.protected_resource())
            if p in ("/.well-known/oauth-authorization-server", "/.well-known/openid-configuration"):
                return self._out(o.as_metadata())
            if p == "/authorize":
                return self._out(o.authorize_get(qs, self._ip()))
            if p == "/support":
                return self._out(o.support())
            if p == "/privacy":
                return self._out(o.privacy())
            return self._send(404)

        def do_DELETE(self):
            return self._send(405, extra={"Allow": "POST"})

        def do_POST(self):
            if not slots.acquire(blocking=False):
                return self._send(503, extra={"Retry-After": "2"})
            try:
                return self._post()
            finally:
                slots.release()

        def _post(self):
            p = self.path.split("?")[0]
            o = app.oauth
            if p == "/mcp":
                return self._mcp()
            if p not in ("/register", "/token", "/authorize/email", "/authorize/code"):
                return self._send(404)
            raw = self._body()
            if raw is None:
                return
            ip = self._ip()
            if p == "/register":
                return self._out(o.register(raw, ip))
            form = {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "replace"), keep_blank_values=True).items()}
            if p == "/token":
                return self._out(o.token(form, ip))
            if p == "/authorize/email":
                return self._out(o.send_email_code(form, ip))
            return self._out(o.verify_code(form, ip))

        def _challenge(self, invalid):
            return self._send(401, b"", extra={"WWW-Authenticate": app.oauth.www_authenticate(invalid)})

        def _mcp(self):
            if not self._origin_ok():
                return self._send(403)
            auth = self.headers.get("Authorization", "")
            if not auth.lower().startswith("bearer "):
                return self._challenge(False)
            claims = tokens.verify(app.keys, auth[7:].strip(), app.oauth.base, app.oauth.resource)
            if not claims:
                return self._challenge(True)
            raw = self._body()
            if raw is None:
                return
            try:
                msg = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                return self._send(400, json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}).encode())
            msgs = msg if isinstance(msg, list) else [msg]
            if not msgs:
                return self._send(400, json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "empty batch"}}).encode())
            email = claims["sub"]
            replies = []
            for m in msgs:
                r = (app.plugin_for(email).handle(m, email) if isinstance(m, dict)
                     else {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}})
                if r is not None:
                    replies.append(r)
            extra = {}
            if any(isinstance(m, dict) and m.get("method") == "initialize" for m in msgs):
                extra["Mcp-Session-Id"] = uuid.uuid4().hex
            if not replies:
                return self._send(202, extra=extra)
            out = replies if isinstance(msg, list) else replies[0]
            return self._send(200, json.dumps(out, ensure_ascii=False).encode("utf-8"), extra=extra)

    return H


def make_server(app, host, port):
    return ThreadingHTTPServer((host, port), make_handler(app))
