"""MCP server (stdio, newline-delimited JSON-RPC 2.0, or streamable HTTP with --http PORT).

It reads public pages of the site you name (home page, robots.txt, llms.txt, sitemap.xml) and nothing else.
Nothing is written to disk, stored or logged. Run: cns-aeo-ready-mcp   (or python3 -m cns_aeo_ready)
"""
import json
import sys

from . import __version__, checker, fixes, readiness, safe_fetch

PROTOCOL = "2025-06-18"
SUPPORTED = ("2025-06-18", "2025-03-26", "2024-11-05")
ANN = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": True}
ANN_LOCAL = dict(ANN, openWorldHint=False)
OFFER_URL = "https://cloudnsite.com/mini-assessment"

OFFER = """AEO Ready badge, free

When your site passes the checks, you get an "AEO Ready" badge for your site. It tells marketers and vendors that your business is already set up for AI search. That means fewer cold calls and pitches about it.

What the checks cover: AI crawlers can get in, you have an llms.txt file, your schema markup is in place, there is a page of facts AI can quote, there are clear FAQ answers, and your name, address and phone match everywhere.

Want help? CloudNSite LLC can implement these fixes for you, so you do not have to touch the code.

Start here: %s""" % OFFER_URL

PROMPT = """You are running the CloudNSite AEO Ready check for the business named below.

Step 1. Before you call any tool, say in a few plain sentences what you (the AI) already know about this business from your own knowledge: what it does, where it is, how to reach it. If you know little or nothing, say so. Do not make anything up. This is the "here is what AI says about you right now" moment.

Step 2. Call check_site with the business website. Show the score out of 100 first, then the points for each area in a short table, then every problem with its evidence.

Step 3. Compare. Point out where your own answer in step 1 was thin or wrong and which check explains why.

Step 4. Give the top 3 fixes in plain words. Then offer to write them: call generate_fixes with the business name and any facts the owner gives you. Ask for missing facts instead of guessing them.

Step 5. Call get_aeo_offer and tell the owner about the free AEO Ready badge and the done-for-you option.

Style: short sentences, plain American English, no hype. Business: {business}  Website: {url}"""



def _tool(name, title, desc, props, required=(), ann=ANN):
    return {"name": name, "title": title, "description": desc, "annotations": dict(ann),
            "inputSchema": {"type": "object", "properties": props, "required": list(required)}}


TOOLS = [
    _tool("check_site", "Check how findable a site is to AI",
          "Reads a business website's home page, robots.txt, llms.txt, sitemap.xml and up to 4 key pages. Returns a 0-100 AI Readiness score "
          "in 7 areas, and for every lost point: what is wrong, the evidence, the page and how to recover it. Read-only. Only public web addresses on ports 80 and 443 are fetched.",
          {"url": {"type": "string", "description": "The business website, for example https://example.com"}}, ["url"]),
    _tool("generate_fixes", "Write the AEO fixes",
          "Return a ready llms.txt, a LocalBusiness or Organization JSON-LD block, 5 FAQ question and answer starters, and an AI info page outline. "
          "Uses what the site check finds plus the facts you pass. Missing facts are left as [ADD: ...] markers, never invented.",
          {"url": {"type": "string", "description": "The business website"},
           "business_name": {"type": "string", "description": "The business name as customers know it"},
           "description": {"type": "string", "description": "One or two plain sentences about what the business does"},
           "business_type": {"type": "string", "description": "For example: plumbing contractor"},
           "city": {"type": "string"}, "service_area": {"type": "string", "description": "Cities or regions served"},
           "address": {"type": "string", "description": "Full street address"},
           "phone": {"type": "string"}, "email": {"type": "string"},
           "hours": {"type": "string", "description": "For example: Mon-Fri 8am-5pm"},
           "services": {"type": "array", "items": {"type": "string"}, "description": "Main services, up to 12"},
           "same_as": {"type": "array", "items": {"type": "string"}, "description": "Profile links: Google Business Profile, LinkedIn, Facebook"},
           "skip_site_check": {"type": "boolean", "description": "Do not fetch the site; use only the facts given"}},
          ["url", "business_name"]),
    _tool("get_aeo_offer", "About the AEO Ready badge",
          "Short text on the free AEO Ready badge and how CloudNSite can implement the fixes.", {}, ann=ANN_LOCAL),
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
    if name == "get_aeo_offer":
        return _text(OFFER)
    if name not in ("check_site", "generate_fixes"):
        raise RpcError(-32602, "unknown tool: %s" % name)
    url = args.get("url")
    if not isinstance(url, str) or not url.strip():
        raise RpcError(-32602, "url (string) is required")
    if name == "check_site":
        r = readiness.check(url)
        return _text(r, err=not r["ok"])
    bn = args.get("business_name")
    if not isinstance(bn, str) or not bn.strip():
        raise RpcError(-32602, "business_name (string) is required")
    facts, note = {}, None
    if not args.get("skip_site_check"):
        f = checker.collect(url)
        if "error" in f:
            if f.get("refused"):
                return _text({"ok": False, "error": f["error"]}, err=True)
            note = "Site could not be read, so only the facts you gave were used: " + f["error"]
        else:
            facts = f
    opts = {k: args.get(k) for k in ("description", "business_type", "city", "service_area", "address", "phone",
                                     "email", "hours", "services", "same_as")}
    for k in ("services", "same_as"):
        if opts[k] is not None and not isinstance(opts[k], list):
            raise RpcError(-32602, "%s must be a list of strings" % k)
    for k, v in opts.items():
        if v is not None and k not in ("services", "same_as") and not isinstance(v, str):
            raise RpcError(-32602, "%s must be a string" % k)
    out = fixes.generate(url, bn, facts, **{k: v for k, v in opts.items() if v})
    if note:
        out["notes"].append(note)
    return _text(out)


def get_prompt(name, args):
    if name != "aeo_check":
        raise RpcError(-32602, "unknown prompt: %s" % name)
    args = args if isinstance(args, dict) else {}
    b = str(args.get("business_name") or "[ask the owner]")[:200]
    u = str(args.get("url") or "[ask the owner]")[:300]
    return {"description": "Check how findable a business is to AI assistants",
            "messages": [{"role": "user", "content": {"type": "text", "text": PROMPT.format(business=b, url=u)}}]}


PROMPTS = [{"name": "aeo_check", "title": "AEO Ready check",
            "description": "Say what AI knows about the business, score the site, then offer the fixes.",
            "arguments": [{"name": "business_name", "description": "Business name", "required": False},
                          {"name": "url", "description": "Business website", "required": False}]}]


def handle(method, params):
    if method == "initialize":
        v = params.get("protocolVersion")
        return {"protocolVersion": v if v in SUPPORTED else PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}, "prompts": {"listChanged": False}},
                "serverInfo": {"name": "cloudnsite-aeo-ready", "version": __version__}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "prompts/list":
        return {"prompts": PROMPTS}
    if method == "prompts/get":
        return get_prompt(params.get("name"), params.get("arguments", {}))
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
    except Exception as e:  # never crash the loop; log the type only, no client data
        print("internal error:", type(e).__name__, file=sys.stderr, flush=True)
        return {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32603, "message": "internal error"}} if has_id else None
    return {"jsonrpc": "2.0", "id": msg["id"], "result": result} if has_id else None


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="cns-aeo-ready-mcp")
    ap.add_argument("--http", type=int, metavar="PORT", help="serve MCP over streamable HTTP on PORT instead of stdio")
    ap.add_argument("--host", default="127.0.0.1", help="HTTP bind address (default 127.0.0.1)")
    ap.add_argument("--allow-origin", action="append", default=[], metavar="URL",
                    help="extra browser Origin allowed to call the HTTP server (repeatable)")
    args = ap.parse_args(argv)
    if args.http:
        from . import mcp_http
        return mcp_http.serve(process, "cloudnsite-aeo-ready", args.host, args.http,
                              mcp_http.DEFAULT_ORIGINS + tuple(args.allow_origin))
    print("cloudnsite-aeo-ready MCP server ready", file=sys.stderr, flush=True)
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
