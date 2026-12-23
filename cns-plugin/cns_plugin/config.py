"""Config: a JSON file (reloaded when it changes, so members can be added without a restart) plus env secrets."""
import json
import os
import re
import threading
from pathlib import Path

FREE_MAIL = {
    "gmail.com", "googlemail.com", "yahoo.com", "ymail.com", "outlook.com", "hotmail.com", "live.com", "msn.com",
    "aol.com", "icloud.com", "me.com", "mac.com", "proton.me", "protonmail.com", "gmx.com", "mail.com", "zoho.com",
    "yandex.com", "comcast.net", "att.net", "sbcglobal.net", "verizon.net", "bellsouth.net", "cox.net",
}
DEFAULTS = {
    "public_base_url": "https://computer-work-is-for-bots.netlify.app",
    "db_path": "cns_plugin.sqlite3",
    "outbox_path": "cns_plugin_outbox.jsonl",
    "library_dir": "",
    "gates": {"show_options": "free", "mini_assessment": "free", "aeo_score": "free",
              "get_visibility_questions": "free", "score_visibility": "free", "full_assessment": "members",
              "aeo_fixes": "members", "list_templates": "members", "search_templates": "members",
              "read_template": "members", "discovery_guide": "members"},
    "members": {"emails": [], "domains": []},
    "revoked": {"emails": [], "domains": []},
    "cta_page": False,
    "reviewer": {"enabled": False, "email": "", "code": ""},
    "extra_redirect_uris": [],
    "allowed_origins": ["https://chatgpt.com", "https://chat.openai.com", "https://claude.ai"],
    "trusted_proxy": False,
    "daily_code_cap": 150,
    "code_per_email_hour": 3,
    "code_per_ip_hour": 10,
    "register_per_ip_hour": 300,
    "max_clients": 20000,
    "access_ttl": 3600,
    "refresh_ttl": 2592000,
    "free_mail_domains": sorted(FREE_MAIL),
}
# Only these redirect URIs may register (exact match). http://localhost is allowed for tests (any port, any path).
REDIRECTS = ("https://chatgpt.com/connector_platform_oauth_redirect", "https://claude.ai/api/mcp/auth_callback",
             "https://claude.com/api/mcp/auth_callback")
# ChatGPT gives each app its own callback id (developers.openai.com/plugins/build/auth, "Redirect URL").
CHATGPT_CALLBACK = re.compile(r"https://chatgpt\.com/connector/oauth/[A-Za-z0-9_-]{1,128}")


def _merge(a, b):
    out = dict(a)
    for k, v in b.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


class Config:
    def __init__(self, path=None, overrides=None):
        self.path = Path(path) if path else None
        self._sig, self._data, self._lock = None, None, threading.Lock()
        self.overrides = overrides or {}
        self.get()

    def get(self):
        with self._lock:
            sig = None
            if self.path and self.path.exists():
                st = self.path.stat()
                sig = (st.st_mtime_ns, st.st_size)
            if self._data is None or sig != self._sig:
                user = json.loads(self.path.read_text("utf-8")) if sig else {}
                d = _merge(_merge(DEFAULTS, user), self.overrides)
                env = os.environ.get("CNS_PLUGIN_PUBLIC_BASE_URL")
                if env:
                    d["public_base_url"] = env
                d["public_base_url"] = d["public_base_url"].rstrip("/")
                self._data, self._sig = d, sig
            return self._data

    def __getitem__(self, k):
        return self.get()[k]

    # ---- helpers
    def free_mail(self, domain):
        return domain in {x.lower() for x in self["free_mail_domains"]}

    def is_member(self, email):
        """Members: a listed verified email, or a listed non-free-mail domain. Revocation wins."""
        email = (email or "").lower()
        dom = email.rsplit("@", 1)[-1]
        rv = self["revoked"]
        if email in {x.lower() for x in rv["emails"]} or dom in {x.lower() for x in rv["domains"]}:
            return False
        m = self["members"]
        if email in {x.lower() for x in m["emails"]}:
            return True
        return dom in {x.lower() for x in m["domains"]} and not self.free_mail(dom)

    def allowed(self, skill, email):
        gate = self["gates"].get(skill, "members")
        return gate == "free" or self.is_member(email)

    def redirect_ok(self, uri):
        if uri in REDIRECTS or uri in self["extra_redirect_uris"] or CHATGPT_CALLBACK.fullmatch(uri):
            return True
        from urllib.parse import urlsplit
        try:
            u = urlsplit(uri)
            return u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1") and not u.fragment
        except ValueError:
            return False


def hmac_keys():
    """CNS_PLUGIN_HMAC_KEYS = 'kid1:secret1,kid2:secret2'. The first signs; all verify (rotation)."""
    raw = os.environ.get("CNS_PLUGIN_HMAC_KEYS", "")
    keys = {}
    for part in raw.split(","):
        if ":" in part:
            kid, s = part.split(":", 1)
            if kid.strip() and len(s.strip()) >= 16:
                keys[kid.strip()] = s.strip().encode()
    if not keys:
        raise RuntimeError("CNS_PLUGIN_HMAC_KEYS is not set (format kid:secret, secret 16+ chars)")
    return keys


def salt():
    s = os.environ.get("CNS_PLUGIN_SALT", "")
    if len(s) < 8:
        raise RuntimeError("CNS_PLUGIN_SALT is not set (8+ chars)")
    return s.encode()
