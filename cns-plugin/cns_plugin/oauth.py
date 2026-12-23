"""OAuth 2.1 authorization server: DCR, email-code sign-in, PKCE S256, refresh rotation with reuse detection."""
import base64
import hashlib
import hmac
import html
import json
import re
import secrets
import time
from urllib.parse import urlencode, urlsplit, parse_qs

from . import tokens
from .store import sha, ct_eq, day

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-']{1,64}@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$")
CODE_TTL, CODE_TRIES, SESSION_TTL, AUTHCODE_TTL = 600, 5, 900, 60
MIN_URL = "https://cloudnsite.com/mini-assessment"


def page(title, body):
    return ("<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>%s</title><style>body{font:16px/1.5 system-ui,sans-serif;max-width:30rem;margin:3rem auto;padding:0 1rem;color:#111}"
            "input[type=text],input[type=email]{width:100%%;padding:.6rem;font-size:1.1rem;margin:.5rem 0}"
            "button{padding:.6rem 1.2rem;font-size:1rem}.small{font-size:.85rem;color:#444}.hp{display:none}</style></head>"
            "<body><h1>%s</h1>%s<p class=small>CloudNSite LLC. Computer Work is for bots.</p></body></html>"
            % (html.escape(title), html.escape(title), body)).encode()


def pkce_ok(verifier, challenge):
    if not isinstance(verifier, str) or not (43 <= len(verifier) <= 128) or not re.fullmatch(r"[A-Za-z0-9\-._~]+", verifier):
        return False
    d = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return hmac.compare_digest(d, challenge or "")


def jresp(code, obj, extra=None):
    return code, {"Content-Type": "application/json", **(extra or {})}, json.dumps(obj).encode()


class OAuth:
    def __init__(self, cfg, store, keys, salt, mailer, on_new_lead):
        self.cfg, self.db, self.keys, self.salt = cfg, store, keys, salt
        self.mailer, self.on_new_lead = mailer, on_new_lead

    # ---- addresses (always from config, never from Host)
    @property
    def base(self):
        return self.cfg["public_base_url"]

    @property
    def resource(self):
        return self.base + "/mcp"

    def uid(self, email):
        return sha(email.lower().encode() + self.salt)

    def _code_hash(self, sid, code):
        return hmac.new(self.keys[next(iter(self.keys))], f"code|{sid}|{code}".encode(), hashlib.sha256).hexdigest()

    # ---- metadata
    def protected_resource(self):
        return jresp(200, {"resource": self.resource, "authorization_servers": [self.base],
                           "bearer_methods_supported": ["header"], "resource_name": "CloudNSite"})

    def as_metadata(self):
        b = self.base
        return jresp(200, {"issuer": b, "authorization_response_iss_parameter_supported": True, "authorization_endpoint": b + "/authorize", "token_endpoint": b + "/token",
                           "registration_endpoint": b + "/register", "response_types_supported": ["code"],
                           "grant_types_supported": ["authorization_code", "refresh_token"],
                           "code_challenge_methods_supported": ["S256"], "token_endpoint_auth_methods_supported": ["none"],
                           "scopes_supported": []})

    def www_authenticate(self, invalid=False):
        v = 'Bearer resource_metadata="%s/.well-known/oauth-protected-resource"' % self.base
        return v + (', error="invalid_token"' if invalid else "")

    # ---- DCR
    def register(self, body, ip):
        c = self.cfg
        if not self.db.hit("reg:ip:" + ip, c["register_per_ip_hour"], 3600):
            return jresp(429, {"error": "slow_down"})
        if self.db.client_count() >= c["max_clients"]:
            return jresp(503, {"error": "temporarily_unavailable"})
        try:
            d = json.loads(body or b"{}")
        except ValueError:
            return jresp(400, {"error": "invalid_client_metadata"})
        uris = d.get("redirect_uris") if isinstance(d, dict) else None
        if not isinstance(uris, list) or not uris or len(uris) > 5 or not all(isinstance(u, str) and c.redirect_ok(u) for u in uris):
            return jresp(400, {"error": "invalid_redirect_uri", "error_description": "redirect_uri is not on the allowed list"})
        name = str(d.get("client_name") or "")[:100]
        cid = "c_" + secrets.token_urlsafe(18)
        self.db.add_client(cid, uris, name)
        return jresp(201, {"client_id": cid, "client_name": name, "redirect_uris": uris, "token_endpoint_auth_method": "none",
                           "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]})

    # ---- /authorize
    def authorize_get(self, qs, ip):
        q = {k: v[0] for k, v in parse_qs(qs).items()}
        cl = self.db.client(q.get("client_id", ""))
        ru = q.get("redirect_uri", "")
        if not cl or ru not in cl["redirect_uris"] or not self.cfg.redirect_ok(ru):
            return 400, {"Content-Type": "text/html; charset=utf-8"}, page("Sign-in error", "<p>This sign-in link is not valid.</p>")
        if q.get("response_type") != "code" or q.get("code_challenge_method") != "S256" or not q.get("code_challenge") \
                or len(q.get("code_challenge", "")) > 128 or len(q.get("state", "")) > 512:
            return 400, {"Content-Type": "text/html; charset=utf-8"}, page("Sign-in error", "<p>This sign-in request is not valid.</p>")
        sid = secrets.token_urlsafe(24)
        self.db.x("INSERT INTO pending(sid,client_id,redirect_uri,state,challenge,created) VALUES(?,?,?,?,?,?)",
                  (sid, cl["client_id"], ru, q.get("state", ""), q["code_challenge"], time.time()))
        return 200, {"Content-Type": "text/html; charset=utf-8"}, self._email_page(sid)

    def _email_page(self, sid, msg=""):
        body = ("%s<p>Enter your email. We send a 6-digit code to confirm it is yours.</p>"
                "<form method=post action='%s/authorize/email'><input type=hidden name=sid value='%s'>"
                "<input type=email name=email placeholder='you@company.com' required autocomplete=email maxlength=254>"
                "<input class=hp type=text name=website tabindex=-1 autocomplete=off>"
                "<button type=submit>Send my code</button></form>"
                "<p class=small>We store your email and which tools you use, not what you type. CloudNSite may follow up with you by email. "
                "<a href='%s/privacy'>Privacy notice</a>.</p>"
                % (msg, html.escape(self.base), html.escape(sid), html.escape(self.base)))
        return page("Sign in to CloudNSite", body)

    def _code_page(self, sid, msg=""):
        body = ("%s<p>If that email can receive a code, one is on its way. It lasts 10 minutes.</p>"
                "<form method=post action='%s/authorize/code'><input type=hidden name=sid value='%s'>"
                "<input type=text name=code inputmode=numeric pattern='[0-9]{6}' maxlength=6 autocomplete=one-time-code required>"
                "<button type=submit>Confirm</button></form>"
                "<p class=small><a href='%s/privacy'>Privacy notice</a>.</p>"
                % (msg, html.escape(self.base), html.escape(sid), html.escape(self.base)))
        return page("Enter your code", body)

    def _pending(self, sid):
        r = self.db.q("SELECT * FROM pending WHERE sid=?", (sid,))
        if not r or r[0]["done"] or time.time() - r[0]["created"] > SESSION_TTL:
            return None
        return r[0]

    def send_email_code(self, form, ip):
        H = {"Content-Type": "text/html; charset=utf-8"}
        sid = form.get("sid", "")
        p = self._pending(sid)
        if not p:
            return 400, H, page("Sign-in error", "<p>This sign-in expired. Start again from your assistant.</p>")
        email = (form.get("email") or "").strip().lower()
        if not EMAIL_RE.match(email) or len(email) > 254:
            return 200, H, self._email_page(sid, "<p>That does not look like an email address.</p>")
        same = (200, H, self._code_page(sid))   # identical answer whatever happens below
        if form.get("website"):                 # honeypot
            return same
        c = self.cfg
        rv = c["reviewer"]
        is_rv = bool(rv.get("enabled") and rv.get("code") and rv.get("email", "").lower() == email)
        ok = (self.db.hit("code:ip:" + ip, c["code_per_ip_hour"], 3600)
              and (is_rv or self.db.hit("code:email:" + sha(email), c["code_per_email_hour"], 3600))
              and self.db.hit("code:global", c["daily_code_cap"], 86400))
        if not ok:
            return same
        if is_rv:
            code = str(rv["code"])
        else:
            code = "%06d" % secrets.randbelow(1000000)
        self.db.x("UPDATE pending SET email=?, code_hash=?, code_exp=?, attempts=0 WHERE sid=?",
                  (email, self._code_hash(sid, code), time.time() + CODE_TTL, sid))
        if not is_rv:
            try:
                self.mailer(email, code)
            except Exception:
                pass                              # the user sees the same page; the operator sees the failure in logs
        return same

    def verify_code(self, form, ip):
        H = {"Content-Type": "text/html; charset=utf-8"}
        sid = form.get("sid", "")
        p = self._pending(sid)
        if not p:
            return 400, H, page("Sign-in error", "<p>This sign-in expired. Start again from your assistant.</p>")
        if not self.db.hit("verify:ip:" + ip, 30, 3600):
            return 429, H, page("Slow down", "<p>Too many tries. Wait a while and start again.</p>")
        code = re.sub(r"\D", "", form.get("code") or "")
        if not p["code_hash"] or time.time() > (p["code_exp"] or 0) or p["attempts"] >= CODE_TRIES:
            return 200, H, self._code_page(sid, "<p>That code is not valid. Start again from your assistant.</p>" if p["attempts"] >= CODE_TRIES
                                           else "<p>That code is not valid.</p>")
        # count the try first, so concurrent guesses cannot beat the limit
        n = self.db.x("UPDATE pending SET attempts=attempts+1 WHERE sid=? AND attempts<?", (sid, CODE_TRIES))
        if not n or not ct_eq(self._code_hash(sid, code), p["code_hash"]):
            return 200, H, self._code_page(sid, "<p>That code is not right.</p>")
        # single use: only one request can flip done 0 -> 1
        if not self.db.x("UPDATE pending SET done=1 WHERE sid=? AND done=0", (sid,)):
            return 400, H, page("Sign-in error", "<p>This code was already used.</p>")
        email = p["email"]
        dom = email.rsplit("@", 1)[-1]
        first = self.db.add_lead(email, dom, self.cfg.free_mail(dom))
        self.db.log_event("sign_in", self.uid(email), "ok")
        if first:
            try:
                self.on_new_lead(email, {"domain": dom, "free_mail": self.cfg.free_mail(dom), "first_seen": day()})
            except Exception:
                pass
        ac = secrets.token_urlsafe(32)
        self.db.x("INSERT INTO authcodes VALUES(?,?,?,?,?,?,0)",
                  (sha(ac), p["client_id"], p["redirect_uri"], p["challenge"], email, time.time() + AUTHCODE_TTL))
        qs = {"code": ac, "iss": self.base}      # RFC 9207: ChatGPT rejects the sign-in without it
        if p["state"]:
            qs["state"] = p["state"]
        target = p["redirect_uri"] + ("&" if urlsplit(p["redirect_uri"]).query else "?") + urlencode(qs)
        if self.cfg["cta_page"]:
            body = ("<p>You are signed in.</p><p><a href='%s'><b>Continue to your assistant</b></a></p>"
                    "<p class=small>Want to talk it through with a person later? <a href='%s'>Book a call</a>.</p>"
                    % (html.escape(target), MIN_URL))
            return 200, H, page("You are in", body)
        return 302, {"Location": target}, b""

    # ---- /token
    def _issue(self, email, client_id, family):
        now = int(time.time())
        c = self.cfg
        access = tokens.sign(self.keys, {"iss": self.base, "aud": self.resource, "sub": email, "client_id": client_id,
                                         "iat": now, "exp": now + c["access_ttl"]})
        rt = secrets.token_urlsafe(40)
        self.db.x("INSERT INTO refresh VALUES(?,?,?,?,?,0)", (sha(rt), family, client_id, email, now + c["refresh_ttl"]))
        return jresp(200, {"access_token": access, "token_type": "Bearer", "expires_in": c["access_ttl"], "refresh_token": rt},
                     {"Cache-Control": "no-store", "Pragma": "no-cache"})

    def token(self, form, ip):
        if not self.db.hit("token:ip:" + ip, 120, 60):
            return jresp(429, {"error": "slow_down"})
        gt = form.get("grant_type")
        cid = form.get("client_id", "")
        if not self.db.client(cid):
            return jresp(401, {"error": "invalid_client"})
        bad = lambda d="": jresp(400, {"error": "invalid_grant", "error_description": d})
        if gt == "authorization_code":
            h = sha(form.get("code", ""))
            r = self.db.q("SELECT * FROM authcodes WHERE code_hash=?", (h,))
            if not r:
                return bad()
            a = r[0]
            if not self.db.x("UPDATE authcodes SET used=1 WHERE code_hash=? AND used=0", (h,)):
                return bad("code already used")
            if time.time() > a["exp"] or a["client_id"] != cid or a["redirect_uri"] != form.get("redirect_uri") \
                    or not pkce_ok(form.get("code_verifier"), a["challenge"]):
                return bad()
            return self._issue(a["email"], cid, secrets.token_urlsafe(12))
        if gt == "refresh_token":
            h = sha(form.get("refresh_token", ""))
            r = self.db.q("SELECT * FROM refresh WHERE token_hash=?", (h,))
            if not r or r[0]["client_id"] != cid:
                return bad()
            t = r[0]
            if self.db.q("SELECT 1 FROM revoked_families WHERE family=?", (t["family"],)):
                return bad()
            if not self.db.x("UPDATE refresh SET used=1 WHERE token_hash=? AND used=0", (h,)):
                self.db.x("INSERT OR IGNORE INTO revoked_families VALUES(?,?)", (t["family"], time.time()))  # reuse: kill the family
                return bad("refresh token reused")
            if time.time() > t["exp"]:
                return bad()
            return self._issue(t["email"], cid, t["family"])
        return jresp(400, {"error": "unsupported_grant_type"})

    def family_revoked_for(self, claims):
        return False

    def support(self):
        body = ("<p>Need help with the CloudNSite plugin? Write to <a href='mailto:ewhite@cloudnsite.com'>ewhite@cloudnsite.com</a>.</p>"
                "<p>Did your sign-in code not arrive? Check spam, then start again from your assistant.</p>"
                "<p><a href='%s/privacy'>Privacy notice</a></p>" % html.escape(self.base))
        return 200, {"Content-Type": "text/html; charset=utf-8"}, page("CloudNSite support", body)

    def privacy(self):
        body = ("<p>This notice covers the CloudNSite plugin, run by CloudNSite LLC.</p>"
                "<p><b>What we collect.</b> Your email address, which tools you use, whether they worked, and the dates. We use your IP "
                "address to limit abuse. We do not store what you type or what the assistant answers. When you ask for a website "
                "check, we read that public website.</p>"
                "<p><b>Why.</b> To sign you in, to run and improve the plugin, and to follow up with you about CloudNSite services. We may "
                "look up business contact details for your email, and we may use your email to show you CloudNSite ads on other sites.</p>"
                "<p><b>Who gets it.</b> Companies that work for us: hosting, email, customer records, contact lookup and ad platforms.</p>"
                "<p><b>How long.</b> A sign-in code works for 10 minutes. A sign-in ends after 30 days without use. We keep your "
                "email and usage record until you ask us to delete it.</p>"
                "<p><b>Your choices.</b> Write to ewhite@cloudnsite.com to see your record, delete it, stop follow-up or stay out of "
                "ads. You can disconnect the plugin in your assistant's settings at any time.</p>")
        return 200, {"Content-Type": "text/html; charset=utf-8"}, page("Privacy notice", body)
