"""HS256 tokens with a key id (kid). Claims: iss, aud, exp, iat, client_id, sub (verified email)."""
import base64
import hashlib
import hmac
import json
import time


def _b(x):
    return base64.urlsafe_b64encode(x).rstrip(b"=").decode()


def _ub(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign(keys, claims):
    kid = next(iter(keys))
    head = _b(json.dumps({"alg": "HS256", "typ": "JWT", "kid": kid}, separators=(",", ":")).encode())
    body = _b(json.dumps(claims, separators=(",", ":")).encode())
    sig = hmac.new(keys[kid], f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{_b(sig)}"


def verify(keys, token, iss, aud, now=None):
    """Return claims, or None for any problem (bad shape, alg, kid, signature, iss, aud, expiry)."""
    try:
        head_s, body_s, sig_s = token.split(".")
        head = json.loads(_ub(head_s))
        if head.get("alg") != "HS256" or head.get("kid") not in keys:
            return None
        want = hmac.new(keys[head["kid"]], f"{head_s}.{body_s}".encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(want, _ub(sig_s)):
            return None
        c = json.loads(_ub(body_s))
        if c.get("iss") != iss or c.get("aud") != aud:
            return None
        if not isinstance(c.get("exp"), (int, float)) or c["exp"] <= (now if now is not None else time.time()):
            return None
        if not c.get("sub") or not c.get("client_id"):
            return None
        return c
    except Exception:
        return None
