"""SQLite persistence: clients, pending sign-ins, auth codes, refresh families, rate limits, analytics, lead ledger."""
import hashlib
import hmac
import json
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients(client_id TEXT PRIMARY KEY, redirect_uris TEXT, name TEXT, created REAL);
CREATE TABLE IF NOT EXISTS pending(sid TEXT PRIMARY KEY, client_id TEXT, redirect_uri TEXT, state TEXT, challenge TEXT,
  created REAL, email TEXT, code_hash TEXT, code_exp REAL, attempts INTEGER DEFAULT 0, done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS authcodes(code_hash TEXT PRIMARY KEY, client_id TEXT, redirect_uri TEXT, challenge TEXT,
  email TEXT, exp REAL, used INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS refresh(token_hash TEXT PRIMARY KEY, family TEXT, client_id TEXT, email TEXT, exp REAL,
  used INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS revoked_families(family TEXT PRIMARY KEY, ts REAL);
CREATE TABLE IF NOT EXISTS rl(key TEXT, ts REAL);
CREATE INDEX IF NOT EXISTS rl_k ON rl(key, ts);
CREATE TABLE IF NOT EXISTS events(ts REAL, day TEXT, skill TEXT, uid TEXT, outcome TEXT);
CREATE TABLE IF NOT EXISTS leads(email TEXT PRIMARY KEY, domain TEXT, free_mail INTEGER, first_seen TEXT, skills_used TEXT DEFAULT '');
"""


def sha(s):
    return hashlib.sha256(s.encode() if isinstance(s, str) else s).hexdigest()


def day(ts=None):
    return time.strftime("%Y-%m-%d", time.gmtime(ts if ts is not None else time.time()))


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(str(path), check_same_thread=False, timeout=10, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)

    def q(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def x(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).rowcount

    # ---- rate limits (sliding window, counted only when allowed)
    def hit(self, key, limit, window, now=None):
        now = now if now is not None else time.time()
        with self.lock:
            self.db.execute("DELETE FROM rl WHERE ts < ?", (now - 90000,))
            n = self.db.execute("SELECT COUNT(*) FROM rl WHERE key=? AND ts>?", (key, now - window)).fetchone()[0]
            if n >= limit:
                return False
            self.db.execute("INSERT INTO rl VALUES(?,?)", (key, now))
            return True

    # ---- clients
    def add_client(self, cid, uris, name):
        self.x("INSERT INTO clients VALUES(?,?,?,?)", (cid, json.dumps(uris), name, time.time()))

    def client(self, cid):
        r = self.q("SELECT * FROM clients WHERE client_id=?", (cid,))
        return {"client_id": cid, "redirect_uris": json.loads(r[0]["redirect_uris"])} if r else None

    def client_count(self):
        return self.q("SELECT COUNT(*) c FROM clients")[0]["c"]

    # ---- leads and analytics
    def add_lead(self, email, domain, free_mail):
        """True when this is the first time we see the email."""
        with self.lock:
            n = self.db.execute("INSERT OR IGNORE INTO leads(email,domain,free_mail,first_seen) VALUES(?,?,?,?)",
                                (email, domain, 1 if free_mail else 0, day())).rowcount
            return n == 1

    def lead_skill(self, email, skill):
        with self.lock:
            r = self.db.execute("SELECT skills_used FROM leads WHERE email=?", (email,)).fetchone()
            if not r:
                return
            have = [s for s in r["skills_used"].split(",") if s]
            if skill not in have:
                have.append(skill)
                self.db.execute("UPDATE leads SET skills_used=? WHERE email=?", (",".join(have), email))

    def log_event(self, skill, uid, outcome):
        self.x("INSERT INTO events VALUES(?,?,?,?,?)", (time.time(), day(), skill, uid, outcome))

    def leads(self):
        return [dict(r) for r in self.q("SELECT email,domain,free_mail,first_seen,skills_used FROM leads ORDER BY first_seen,email")]

    def rollup(self):
        per_user = [dict(r) for r in self.q("SELECT uid, COUNT(*) uses FROM events WHERE skill!='sign_in' GROUP BY uid ORDER BY uses DESC, uid")]
        top = [dict(r) for r in self.q("SELECT skill, COUNT(*) uses FROM events WHERE skill!='sign_in' GROUP BY skill ORDER BY uses DESC, skill")]
        sign = self.q("SELECT COUNT(DISTINCT uid) c FROM events WHERE skill='sign_in'")[0]["c"]
        used = self.q("SELECT COUNT(DISTINCT uid) c FROM events WHERE skill!='sign_in'")[0]["c"]
        two = self.q("SELECT COUNT(*) c FROM (SELECT uid FROM events GROUP BY uid HAVING COUNT(DISTINCT day)>=2)")[0]["c"]
        return {"uses_per_user": per_user, "top_skills": top,
                "funnel": {"sign_ins": sign, "used_a_skill": used, "two_or_more_sessions": two}}


def ct_eq(a, b):
    return hmac.compare_digest(a.encode(), b.encode())
