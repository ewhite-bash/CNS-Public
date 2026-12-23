"""Wires config, store, OAuth, tools. `on_new_lead` and `send_code` are pluggable."""
import json
import os
import time
from pathlib import Path

from . import config as C
from .oauth import OAuth
from .store import Store, sha
from .tools import Plugin


def outbox_mailer(path):
    """Default mailer: appends a JSON line to a local file. The real mailer replaces this."""
    def send(email, code):
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.time(), "email": email, "code": code}) + "\n")
    return send


def no_lead_hook(email, meta):
    """Default on_new_lead hook: does nothing. Replace via App(on_new_lead=...)."""


class App:
    def __init__(self, cfg, keys=None, salt=None, send_code=None, on_new_lead=no_lead_hook):
        self.cfg = cfg
        self.keys = keys or C.hmac_keys()
        self.salt = salt or C.salt()
        self.db = Store(self._rel(cfg["db_path"]))
        self.send_code = send_code or outbox_mailer(self._rel(cfg["outbox_path"]))
        self.oauth = OAuth(cfg, self.db, self.keys, self.salt, lambda e, c: self.send_code(e, c), on_new_lead)

    def _rel(self, p):
        p = Path(p)
        if p.is_absolute() or not self.cfg.path:
            return p
        return self.cfg.path.parent / p

    def plugin_for(self, email):
        uid = self.oauth.uid(email)

        def record(skill, outcome):
            self.db.log_event(skill, uid, outcome)
            if outcome == "ok":
                self.db.lead_skill(email, skill)
        return Plugin(self.cfg, record)
