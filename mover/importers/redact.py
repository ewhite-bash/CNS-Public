"""Local redaction. Runs BEFORE anything is written. Idempotent: placeholders never re-match."""
import re

# Header strings are built by concatenation so no literal key header sits in this file.
_D = "-" * 5
_PEM_BEGIN = _D + "BEGIN"
_PEM_END = _D + "END"
_PEM = re.compile(
    re.escape(_PEM_BEGIN) + r"[A-Z ]*PRIVATE KEY" + _D + r"[\s\S]*?(?:" + re.escape(_PEM_END)
    + r"[A-Z ]*PRIVATE KEY" + _D + r"|\Z)")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}")
_KEYS = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16})\b")
_KEYS2 = re.compile(r"\b(?:AIza[0-9A-Za-z_-]{35}|github_pat_[A-Za-z0-9_]{22,})(?![A-Za-z0-9_-])")
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}")
_BASIC = re.compile(r"(?i)\b(Authorization\s*[:=]\s*)Basic\s+[A-Za-z0-9+/=._-]{6,}")
_PWPHRASE = re.compile(
    r"(?i)\b(password|passcode|passphrase|pw)(\s+is\s+|\s+was\s+|\s*[:=]\s*)(?!\[REDACTED)"
    r"(?!(?:required|too|incorrect|wrong|invalid|correct|set|reset|expired|empty|missing|not|the|a|an|your|my|"
    r"stored|hashed|changed|case|at|for|to|and|or|must|should|can|will)\b)(\"[^\"\n]+\"|'[^'\n]+'|\S+)")
_SECRET = re.compile(
    r"(?i)\b([A-Za-z0-9_-]*(?:password|passwd|pwd|secret|api[_-]?key|token))(\s*[:=]\s*)(?!\[REDACTED)\S+")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_SSN = re.compile(r"(?<![\d-])(?<!\d )(?:\d{3}-\d{2}-\d{4}|\d{3} \d{2} \d{4})(?![\d-])(?! \d)")
# A bare 9-digit number is an SSN only right after an SSN label (order numbers, budgets etc. stay).
_SSN_KW = re.compile(r"(?i)\b(ssn|ss#|social security(?: number| no\.?| #)?)(\s*[:#=-]?\s*)(\d{9})(?!\d)")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{1,4}){3,10}\b")
_ACCT = re.compile(
    r"(?i)\b(account|acct|routing|iban)\b(\.?\s*(?:no\.?|number|num|#)?\s*[:=#-]?\s*)"
    r"(\d[\d -]{2,30}\d|[A-Z]{2}\d{2}[A-Z0-9 ]{8,30})")
_CARD = re.compile(r"(?<![\d])(?:\d[ -]?){12,18}\d(?![\d])")
_PHONE = re.compile(r"(?<![\w])(?:\+?1[ .-]?)?(?:\(\d{3}\)\s?|\d{3}[ .-])\d{3}[ .-]\d{4}(?!\d)")
# International: +CC then 2-6 digit groups (9-15 digits total). Checked in code so short counts stay.
_PHONE_INTL = re.compile(r"(?<![\w+])\+\d{1,3}(?:[ .-]?\(?\d{1,5}\)?){2,6}(?![\d])")
# UK national format: 0 + area/mobile, 10-11 digits, optionally grouped.
_PHONE_UK = re.compile(r"(?<![\w+.,$-])0(?:7\d{3}|[1-3]\d{2,4})[ -]?\d{3}[ -]?\d{3,4}(?![\d.,]?\d)")
# Bare 10-digit North American number (area and exchange start 2-9, so epoch times starting 1 stay).
_PHONE_BARE = re.compile(r"(?<![\w.,$+-])[2-9]\d{2}[2-9]\d{6}(?![\d]|[.,]\d)")

TYPES = ["private_key", "jwt", "api_key", "bearer", "secret_assignment", "email", "ssn",
         "account_number", "iban", "card_number", "phone"]


def _luhn(digits):
    s, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        s += d
        alt = not alt
    return s % 10 == 0


def _iban_ok(compact):
    if not 15 <= len(compact) <= 34:
        return False
    r = compact[4:] + compact[:4]
    return int("".join(str(int(c, 36)) for c in r)) % 97 == 1


def redact(text, counts=None):
    """Return redacted text; add per-type counts into `counts` dict if given."""
    if counts is None:
        counts = {}

    def bump(t):
        counts[t] = counts.get(t, 0) + 1

    def sub(rx, t, repl):
        nonlocal text
        def f(m):
            bump(t)
            return repl(m) if callable(repl) else repl
        text = rx.sub(f, text)

    sub(_PEM, "private_key", "[REDACTED-PRIVATE-KEY]")
    sub(_JWT, "jwt", "[REDACTED-JWT]")
    sub(_KEYS, "api_key", "[REDACTED-KEY]")
    sub(_KEYS2, "api_key", "[REDACTED-KEY]")
    sub(_BASIC, "bearer", lambda m: m.group(1) + "Basic [REDACTED-TOKEN]")
    sub(_BEARER, "bearer", "Bearer [REDACTED-TOKEN]")
    sub(_SECRET, "secret_assignment", lambda m: m.group(1) + m.group(2) + "[REDACTED-SECRET]")
    sub(_PWPHRASE, "secret_assignment", lambda m: m.group(1) + m.group(2) + "[REDACTED-SECRET]")
    sub(_EMAIL, "email", "[REDACTED-EMAIL]")
    sub(_ACCT, "account_number", lambda m: m.group(1) + m.group(2) + "[REDACTED-ACCOUNT]")
    def iban(m):
        groups = m.group(0).split(" ")
        for j in range(len(groups), 0, -1):
            if _iban_ok("".join(groups[:j])):
                bump("iban")
                return "[REDACTED-IBAN]" + (" " + " ".join(groups[j:]) if j < len(groups) else "")
        return m.group(0)
    text = _IBAN.sub(iban, text)
    sub(_SSN_KW, "ssn", lambda m: m.group(1) + m.group(2) + "[REDACTED-SSN]")
    sub(_SSN, "ssn", "[REDACTED-SSN]")

    def card(m):
        d = re.sub(r"\D", "", m.group(0))
        if 13 <= len(d) <= 19 and _luhn(d):
            bump("card_number")
            return "[REDACTED-CARD]"
        return m.group(0)
    text = _CARD.sub(card, text)
    sub(_PHONE, "phone", "[REDACTED-PHONE]")

    def intl(m):
        if 9 <= len(re.sub(r"\D", "", m.group(0))) <= 15:
            bump("phone")
            return "[REDACTED-PHONE]"
        return m.group(0)
    text = _PHONE_INTL.sub(intl, text)
    sub(_PHONE_UK, "phone", "[REDACTED-PHONE]")
    sub(_PHONE_BARE, "phone", "[REDACTED-PHONE]")
    return text
