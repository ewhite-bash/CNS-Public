import base64, hashlib, json, os, re, secrets, shutil, subprocess, sys, tempfile, threading, time, unittest
import urllib.request, urllib.error, urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["CNS_PLUGIN_HMAC_KEYS"] = "k1:0123456789abcdef0123,k0:fedcba9876543210fedc"
os.environ["CNS_PLUGIN_SALT"] = "testsalt123"
from cns_plugin import tokens, tools, visibility
from cns_plugin.app import App
from cns_plugin.config import Config
from cns_plugin.mcp_http import make_server
from cns_plugin.oauth import pkce_ok
from cns_plugin.store import Store

KEYS = {"k1": b"0123456789abcdef0123", "k0": b"fedcba9876543210fedc"}
BASE = "https://example.test"


def s256(v):
    return base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()


def mkcfg(d, **o):
    p = Path(d) / "cfg.json"
    lib = Path(d) / "lib" / "skills" / "estimate"
    lib.mkdir(parents=True, exist_ok=True)
    (lib / "SKILL.md").write_text("---\nname: Estimate\ndescription: Write an estimate\n---\nBody of estimate\n")
    data = {"public_base_url": BASE, "library_dir": str(Path(d) / "lib")}
    data.update(o)
    p.write_text(json.dumps(data))
    return p


class Unit(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.cfgp = mkcfg(self.d, members={"emails": ["vip@gmail.com"], "domains": ["acme.com", "gmail.com"]},
                          revoked={"emails": ["bad@acme.com"], "domains": ["gone.com"]})
        self.cfg = Config(self.cfgp)
        self.outbox = []
        self.leads = []
        self.app = App(self.cfg, KEYS, b"salt", send_code=lambda e, c: self.outbox.append((e, c)),
                       on_new_lead=lambda e, m: self.leads.append((e, m)))
        self.o = self.app.oauth

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    # ---- gates
    def test_gates(self):
        c = self.cfg
        self.assertTrue(c.allowed("aeo_score", "anyone@gmail.com"))
        self.assertFalse(c.allowed("aeo_fixes", "anyone@gmail.com"))
        self.assertTrue(c.allowed("aeo_fixes", "vip@gmail.com"))        # verified email
        self.assertTrue(c.allowed("aeo_fixes", "x@acme.com"))           # non-free domain
        self.assertFalse(c.allowed("aeo_fixes", "other@gmail.com"))     # free-mail domain entry ignored
        self.assertFalse(c.allowed("aeo_fixes", "bad@acme.com"))        # revoked email
        self.assertFalse(c.allowed("unknown_skill", "other@gmail.com"))       # default is members only

    def test_revoked_domain(self):
        self.cfgp.write_text(json.dumps({"members": {"domains": ["gone.com"]}, "revoked": {"domains": ["gone.com"]}}))
        self.assertFalse(Config(self.cfgp).is_member("a@gone.com"))

    # ---- tokens
    def test_token_sign_verify(self):
        now = int(time.time())
        cl = {"iss": BASE, "aud": BASE + "/mcp", "sub": "a@b.com", "client_id": "c", "exp": now + 60}
        t = tokens.sign(KEYS, cl)
        self.assertEqual(tokens.verify(KEYS, t, BASE, BASE + "/mcp")["sub"], "a@b.com")
        self.assertIsNone(tokens.verify(KEYS, t, BASE, BASE + "/other"))       # wrong aud
        self.assertIsNone(tokens.verify(KEYS, t, "https://evil", BASE + "/mcp"))  # wrong iss
        self.assertIsNone(tokens.verify(KEYS, t + "x", BASE, BASE + "/mcp"))   # bad sig
        self.assertIsNone(tokens.verify({"k1": b"another-secret-key-xx"}, t, BASE, BASE + "/mcp"))
        old = tokens.sign(KEYS, dict(cl, exp=now - 1))
        self.assertIsNone(tokens.verify(KEYS, old, BASE, BASE + "/mcp"))       # expired
        self.assertIsNotNone(tokens.verify({"k0": KEYS["k0"], "k1": KEYS["k1"]}, t, BASE, BASE + "/mcp"))  # rotation: any kid verifies
        none = base64.urlsafe_b64encode(b'{"alg":"none","kid":"k1"}').rstrip(b"=").decode() + "." + t.split(".")[1] + "."
        self.assertIsNone(tokens.verify(KEYS, none, BASE, BASE + "/mcp"))

    def test_pkce(self):
        v = secrets.token_urlsafe(40)
        self.assertTrue(pkce_ok(v, s256(v)))
        self.assertFalse(pkce_ok(v + "a", s256(v)))
        self.assertFalse(pkce_ok("short", s256("short")))

    # ---- flows
    def register(self, uri="http://localhost:9/cb"):
        code, _, body = self.o.register(json.dumps({"redirect_uris": [uri]}).encode(), "1.1.1.1")
        return code, json.loads(body)

    def test_redirect_allowlist(self):
        self.assertEqual(self.register("https://chatgpt.com/connector_platform_oauth_redirect")[0], 201)
        self.assertEqual(self.register("https://claude.ai/api/mcp/auth_callback")[0], 201)
        self.assertEqual(self.register("http://localhost:3000/x")[0], 201)
        for bad in ("https://evil.com/cb", "http://chatgpt.com/connector_platform_oauth_redirect", "http://localhost.evil.com/cb",
                    "https://chatgpt.com/connector_platform_oauth_redirect/extra", "javascript:alert(1)"):
            self.assertEqual(self.register(bad)[0], 400, bad)

    def start(self, uri="http://localhost:9/cb"):
        _, cl = self.register(uri)
        self.ver = secrets.token_urlsafe(40)
        qs = urllib.parse.urlencode({"response_type": "code", "client_id": cl["client_id"], "redirect_uri": uri, "state": "st",
                                     "code_challenge": s256(self.ver), "code_challenge_method": "S256"})
        code, _, page = self.o.authorize_get(qs, "2.2.2.2")
        self.assertEqual(code, 200)
        self.assertIn(b"/privacy", page)
        sid = re.search(rb"name=sid value='([^']+)'", page).group(1).decode()
        return cl["client_id"], sid, uri

    def sign_in(self, email="u@acme.com"):
        cid, sid, uri = self.start()
        self.o.send_email_code({"sid": sid, "email": email}, "2.2.2.2")
        code = self.outbox[-1][1]
        return cid, sid, uri, code

    def test_real_assistant_callbacks(self):
        ok = self.cfg.redirect_ok
        for u in ("https://chatgpt.com/connector/oauth/AbC_12-x", "https://chatgpt.com/connector_platform_oauth_redirect",
                  "https://claude.ai/api/mcp/auth_callback", "https://claude.com/api/mcp/auth_callback"):
            self.assertTrue(ok(u), u)
        for u in ("https://chatgpt.com/connector/oauth/", "https://chatgpt.com/connector/oauth/a/../../x",
                  "https://chatgpt.com/connector/oauth/a?next=https://evil.example", "https://chatgpt.com.evil.example/connector/oauth/a",
                  "http://chatgpt.com/connector/oauth/a", "https://chatgpt.com/connector/oauth/a\n"):
            self.assertFalse(ok(u), u)

    def test_issuer_is_returned(self):
        md = json.loads(self.o.as_metadata()[2])
        self.assertTrue(md["authorization_response_iss_parameter_supported"])
        _, sid, _, code = self.sign_in("iss@acme.com")
        loc = self.o.verify_code({"sid": sid, "code": code}, "2.2.2.2")[1]["Location"]
        from urllib.parse import parse_qs, urlsplit
        self.assertEqual(parse_qs(urlsplit(loc).query)["iss"], [md["issuer"]])

    def test_reviewer_signs_in_without_email(self):
        self.cfg.get()["reviewer"] = {"enabled": True, "email": "rev@acme.com", "code": "424242"}
        for i in range(5):
            _, sid, _ = self.start()
            self.o.send_email_code({"sid": sid, "email": "rev@acme.com"}, "3.3.3.%d" % i)
            self.assertEqual(self.o.verify_code({"sid": sid, "code": "424242"}, "3.3.3.%d" % i)[0], 302)
        self.assertEqual(self.outbox, [])
        self.cfg.get()["reviewer"]["enabled"] = False
        _, sid, _ = self.start()
        self.o.send_email_code({"sid": sid, "email": "rev@acme.com"}, "3.3.3.9")
        self.assertEqual(self.o.verify_code({"sid": sid, "code": "424242"}, "3.3.3.9")[0], 200)

    def test_authorize_rejects_bad_requests(self):
        _, cl = self.register()
        base = {"response_type": "code", "client_id": cl["client_id"], "redirect_uri": "http://localhost:9/cb",
                "code_challenge": "x" * 43, "code_challenge_method": "S256"}
        self.assertEqual(self.o.authorize_get(urllib.parse.urlencode(base), "i")[0], 200)
        self.assertEqual(self.o.authorize_get(urllib.parse.urlencode(dict(base, code_challenge_method="plain")), "i")[0], 400)
        self.assertEqual(self.o.authorize_get(urllib.parse.urlencode(dict(base, redirect_uri="http://localhost:10/cb")), "i")[0], 400)
        self.assertEqual(self.o.authorize_get(urllib.parse.urlencode(dict(base, client_id="nope")), "i")[0], 400)

    def exchange(self, cid, uri, ac, ver=None):
        return self.o.token({"grant_type": "authorization_code", "client_id": cid, "code": ac, "redirect_uri": uri,
                             "code_verifier": ver or self.ver}, "3.3.3.3")

    def full_login(self, email="u@acme.com"):
        cid, sid, uri, code = self.sign_in(email)
        st, h, _ = self.o.verify_code({"sid": sid, "code": code}, "2.2.2.2")
        self.assertEqual(st, 302)
        ac = urllib.parse.parse_qs(urllib.parse.urlsplit(h["Location"]).query)["code"][0]
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(h["Location"]).query)["state"], ["st"])
        return cid, uri, ac

    def test_code_single_use_and_session_binding(self):
        cid, sid, uri, code = self.sign_in()
        # a different pending session cannot use this code
        _, sid2, _ = self.start()
        self.o.send_email_code({"sid": sid2, "email": "other@acme.com"}, "9.9.9.9")
        st, _, _ = self.o.verify_code({"sid": sid2, "code": code}, "2.2.2.2")
        self.assertEqual(st, 200)   # wrong code page, no redirect
        self.assertEqual(self.o.verify_code({"sid": sid, "code": code}, "2.2.2.2")[0], 302)
        self.assertEqual(self.o.verify_code({"sid": sid, "code": code}, "2.2.2.2")[0], 400)   # single use

    def test_code_lockout(self):
        cid, sid, uri, code = self.sign_in()
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.assertEqual(self.o.verify_code({"sid": sid, "code": wrong}, "2.2.2.2")[0], 200)
        self.assertEqual(self.o.verify_code({"sid": sid, "code": code}, "2.2.2.2")[0], 200)   # locked: even the right code fails
        self.assertEqual(self.db_attempts(sid), 5)

    def db_attempts(self, sid):
        return self.app.db.q("SELECT attempts FROM pending WHERE sid=?", (sid,))[0]["attempts"]

    def test_code_stored_hashed_and_expiry(self):
        cid, sid, uri, code = self.sign_in()
        row = self.app.db.q("SELECT code_hash FROM pending WHERE sid=?", (sid,))[0]["code_hash"]
        self.assertNotIn(code, row)
        self.app.db.x("UPDATE pending SET code_exp=? WHERE sid=?", (time.time() - 1, sid))
        self.assertEqual(self.o.verify_code({"sid": sid, "code": code}, "2.2.2.2")[0], 200)

    def test_send_limits_same_response_honeypot_cap(self):
        cid, sid, uri = self.start()
        r1 = self.o.send_email_code({"sid": sid, "email": "a@acme.com"}, "5.5.5.5")
        n = len(self.outbox)
        for _ in range(5):
            r = self.o.send_email_code({"sid": sid, "email": "a@acme.com"}, "5.5.5.5")
        self.assertEqual(len(self.outbox), 3)              # 3 per email per hour
        self.assertEqual(r[2], r1[2])                      # identical page when limited
        self.assertEqual(self.o.send_email_code({"sid": sid, "email": "z@acme.com", "website": "x"}, "6.6.6.6")[2], r1[2])
        self.assertEqual(len(self.outbox), 3)              # honeypot sends nothing
        for i in range(12):                                # 10 per IP per hour
            self.o.send_email_code({"sid": sid, "email": "p%d@acme.com" % i}, "7.7.7.7")
        self.assertEqual(len(self.outbox), 3 + 10)
        self.cfg.get()["daily_code_cap"] = 14              # global daily cap
        self.o.send_email_code({"sid": sid, "email": "q1@acme.com"}, "8.8.8.1")
        self.o.send_email_code({"sid": sid, "email": "q2@acme.com"}, "8.8.8.2")
        self.assertEqual(len(self.outbox), 14)

    def test_pkce_and_binding_at_token(self):
        cid, uri, ac = self.full_login("t1@acme.com")
        self.assertEqual(self.exchange(cid, uri, ac, "x" * 50)[0], 400)      # wrong verifier burns the code
        self.assertEqual(self.exchange(cid, uri, ac)[0], 400)
        cid, uri, ac = self.full_login("t2@acme.com")
        self.assertEqual(self.o.token({"grant_type": "authorization_code", "client_id": cid, "code": ac, "redirect_uri": "http://localhost:9/other",
                                       "code_verifier": self.ver}, "3.3.3.3")[0], 400)
        cid, uri, ac = self.full_login("t3@acme.com")
        self.assertEqual(self.o.token({"grant_type": "authorization_code", "client_id": "c_other", "code": ac, "redirect_uri": uri,
                                       "code_verifier": self.ver}, "3.3.3.3")[0], 401)
        cid, uri, ac = self.full_login("t4@acme.com")
        st, _, body = self.exchange(cid, uri, ac)
        self.assertEqual(st, 200)
        d = json.loads(body)
        c = tokens.verify(KEYS, d["access_token"], BASE, BASE + "/mcp")
        self.assertEqual((c["sub"], c["client_id"]), ("t4@acme.com", cid))
        self.assertEqual(self.exchange(cid, uri, ac)[0], 400)                 # code reuse

    def test_auth_code_expiry(self):
        cid, uri, ac = self.full_login()
        self.app.db.x("UPDATE authcodes SET exp=?", (time.time() - 1,))
        self.assertEqual(self.exchange(cid, uri, ac)[0], 400)

    def test_refresh_rotation_and_reuse_detection(self):
        cid, uri, ac = self.full_login()
        t1 = json.loads(self.exchange(cid, uri, ac)[2])
        rf = lambda t: self.o.token({"grant_type": "refresh_token", "client_id": cid, "refresh_token": t}, "3.3.3.3")
        st, _, b = rf(t1["refresh_token"])
        self.assertEqual(st, 200)
        t2 = json.loads(b)
        self.assertNotEqual(t2["refresh_token"], t1["refresh_token"])
        self.assertEqual(rf(t1["refresh_token"])[0], 400)       # reuse
        self.assertEqual(rf(t2["refresh_token"])[0], 400)       # whole family revoked

    def test_lead_ledger_and_hook(self):
        self.full_login("Lead@Acme.com".lower())
        self.full_login("lead@acme.com")
        self.assertEqual(len(self.leads), 1)                    # hook only on first sight
        self.assertEqual(self.leads[0][1]["domain"], "acme.com")
        self.full_login("pat@gmail.com")
        rows = {l["email"]: l for l in self.app.db.leads()}
        self.assertEqual(rows["lead@acme.com"]["free_mail"], 0)
        self.assertEqual(rows["pat@gmail.com"]["free_mail"], 1)
        self.assertTrue(rows["lead@acme.com"]["first_seen"])
        p = self.app.plugin_for("lead@acme.com")
        p.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "show_options", "arguments": {}}}, "lead@acme.com")
        self.assertIn("show_options", {l["email"]: l for l in self.app.db.leads()}["lead@acme.com"]["skills_used"])

    def test_locked_message_and_analytics(self):
        p = self.app.plugin_for("nobody@gmail.com")
        r = p.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                      "params": {"name": "aeo_fixes", "arguments": {"answers": {"secret": "private text"}}}}, "nobody@gmail.com")
        txt = r["result"]["content"][0]["text"]
        self.assertIn("This one is locked", txt)
        self.assertIn("https://cloudnsite.com", txt)
        self.assertNotIn("Book", txt)
        self.assertNotIn("—", txt)
        ev = self.app.db.q("SELECT * FROM events")
        self.assertEqual([(e["skill"], e["outcome"]) for e in ev], [("aeo_fixes", "locked")])
        self.assertNotIn("nobody", json.dumps([dict(e) for e in ev]))   # hashed id only
        self.assertNotIn("private", json.dumps([dict(e) for e in ev]))
        ru = self.app.db.rollup()
        self.assertEqual(ru["top_skills"][0]["skill"], "aeo_fixes")

    def test_tools_annotations_and_descriptions(self):
        for t in tools.TOOLS:
            self.assertTrue(t["annotations"]["readOnlyHint"], t["name"])
            self.assertLessEqual(len(t["description"]), 320)
            self.assertNotIn("—", t["description"])
        self.assertEqual([t["name"] for t in tools.TOOLS], ["show_options", "aeo_score", "get_visibility_questions", "score_visibility",
                         "aeo_fixes",
                         "list_templates", "search_templates", "read_template", "discovery_guide"])

    def test_split_from_workflow_assessment(self):
        # Eric 2026-12-23 "Split the jobs": no assessment tool here, one pointer to it, and an old call gets a clear error
        self.assertFalse([t["name"] for t in tools.TOOLS if "assessment" in t["name"] or "take over" in t["description"]])
        self.assertEqual(tools.START_TEXT.count(tools.MIN_URL), 1)
        self.assertEqual(tools.START_TEXT.count(tools.WORKFLOW_PLUGIN_URL), 1)
        i = json.loads((Path(__file__).resolve().parents[1] / "submission" / "plugin.json").read_text())["extensions"]["com.openai"]["interface"]
        self.assertLessEqual(max(len(i["displayName"]), len(i["shortDescription"])), 30)   # directory limit
        r = self.app.plugin_for("m@acme.com").handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "mini_assessment", "arguments": {}}}, "m@acme.com")
        self.assertEqual(r["error"]["code"], -32602)

    def test_visibility(self):
        qs = visibility.questions("parking lot striping", "Atlanta, GA", "property managers")["questions"]
        self.assertEqual(len(set(qs)), 5)
        res = [{"question": q, "businesses": ["Best Lines", "Thrare Contracting"] if i == 0 else ["Best Lines"]} for i, q in enumerate(qs)]
        r = tools.score_visibility({"business_name": "Thrare Contracting LLC", "url": "https://www.thrarecontracting.com", "results": res})
        self.assertEqual((r["visibility_score"], r["answers"][0]["position"], r["named_most_often"]), (20, 2, [{"business": "Best Lines", "answers": 5}]))
        # a question that names the business, or a repeat, never counts; too few real ones means no score at all
        bad = res[:2] + [{"question": "Is Thrare Contracting good?", "businesses": ["Thrare Contracting"]}, dict(res[0])]
        r = tools.score_visibility({"business_name": "Thrare Contracting", "url": "thrarecontracting.com", "results": bad})
        self.assertEqual((r["ok"], r["status"], len(r["skipped"])), (False, "not measured", 2))
        self.assertNotIn("visibility_score", r)
        n = visibility._norm
        self.assertFalse(visibility._same("Pro Striping Co", n("Pro")))
        self.assertTrue(visibility._same("Thrare Contracting", n("Thrare Contracting Services LLC")))
        with self.assertRaises(tools.RpcError):
            tools.score_visibility({"business_name": "A", "url": "a.com", "results": [{"question": "x"}]})

    def test_member_tools(self):
        p = self.app.plugin_for("m@acme.com")
        call = lambda n, a: p.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": n, "arguments": a}}, "m@acme.com")["result"]
        self.assertIn("Estimate", call("list_templates", {})["content"][0]["text"])
        self.assertIn("Body of estimate", call("read_template", {"id": "estimate"})["content"][0]["text"])
        self.assertIn("Prepare", call("discovery_guide", {})["content"][0]["text"])


class E2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.cfgp = mkcfg(cls.d, public_base_url="http://127.0.0.1:0")
        env = dict(os.environ)
        s = __import__("socket").socket(); s.bind(("127.0.0.1", 0)); cls.port = s.getsockname()[1]; s.close()
        cls.base = "http://127.0.0.1:%d" % cls.port
        cls.cfgp.write_text(json.dumps({"public_base_url": cls.base, "library_dir": str(Path(cls.d) / "lib"), "db_path": "t.sqlite3",
                                        "outbox_path": "outbox.jsonl"}))
        cls.proc = subprocess.Popen([sys.executable, "-m", "cns_plugin.server", "--http", str(cls.port), "--config", str(cls.cfgp)],
                                    cwd=str(Path(__file__).resolve().parents[1]), env=env, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                urllib.request.urlopen(cls.base + "/health", timeout=1)
                break
            except Exception:
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.d, ignore_errors=True)

    def req(self, method, path, data=None, headers=None, form=False):
        body = None
        h = dict(headers or {})
        if data is not None:
            body = urllib.parse.urlencode(data).encode() if form else json.dumps(data).encode()
            h["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
        r = urllib.request.Request(self.base + path, data=body, headers=h, method=method)
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        op = urllib.request.build_opener(NoRedirect)
        try:
            with op.open(r, timeout=10) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def rpc(self, tok, method, params=None, id=1):
        st, h, b = self.req("POST", "/mcp", {"jsonrpc": "2.0", "id": id, "method": method, "params": params or {}},
                            {"Authorization": "Bearer " + tok})
        return st, json.loads(b) if b else None

    def test_full_flow(self):
        # unauthenticated -> 401 with metadata pointer
        st, h, _ = self.req("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(st, 401)
        self.assertEqual(h["WWW-Authenticate"], 'Bearer resource_metadata="%s/.well-known/oauth-protected-resource"' % self.base)
        st, _, b = self.req("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize"}, {"Authorization": "Bearer junk"})
        self.assertEqual(st, 401)
        # metadata
        st, _, b = self.req("GET", "/.well-known/oauth-protected-resource")
        self.assertEqual(json.loads(b)["resource"], self.base + "/mcp")
        st, _, b = self.req("GET", "/.well-known/oauth-authorization-server")
        md = json.loads(b)
        self.assertEqual(md["code_challenge_methods_supported"], ["S256"])
        self.assertEqual(md["issuer"], self.base)
        # DCR: bad rejected, localhost accepted
        self.assertEqual(self.req("POST", "/register", {"redirect_uris": ["https://evil.com/cb"]})[0], 400)
        st, _, b = self.req("POST", "/register", {"redirect_uris": ["http://localhost:5555/cb"], "client_name": "Fake ChatGPT"})
        self.assertEqual(st, 201)
        cid = json.loads(b)["client_id"]
        ver = secrets.token_urlsafe(40)
        qs = urllib.parse.urlencode({"response_type": "code", "client_id": cid, "redirect_uri": "http://localhost:5555/cb", "state": "xyz",
                                     "code_challenge": s256(ver), "code_challenge_method": "S256"})
        st, h, page = self.req("GET", "/authorize?" + qs)
        self.assertEqual(st, 200)
        self.assertIn("Content-Security-Policy", h)
        self.assertIn(b"/privacy", page)
        sid = re.search(rb"name=sid value='([^']+)'", page).group(1).decode()
        st, _, _ = self.req("POST", "/authorize/email", {"sid": sid, "email": "Pat@Example.org"}, form=True)
        self.assertEqual(st, 200)
        outbox = [json.loads(l) for l in (Path(self.d) / "outbox.jsonl").read_text().splitlines()]
        self.assertEqual(outbox[-1]["email"], "pat@example.org")
        st, h, _ = self.req("POST", "/authorize/code", {"sid": sid, "code": outbox[-1]["code"]}, form=True)
        self.assertEqual(st, 302)
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(h["Location"]).query)
        self.assertEqual(q["state"], ["xyz"])
        st, _, b = self.req("POST", "/token", {"grant_type": "authorization_code", "client_id": cid, "code": q["code"][0],
                                               "redirect_uri": "http://localhost:5555/cb", "code_verifier": ver}, form=True)
        self.assertEqual(st, 200)
        tok = json.loads(b)
        at = tok["access_token"]
        # MCP
        st, r = self.rpc(at, "initialize", {"protocolVersion": "2025-06-18"})
        self.assertEqual(r["result"]["serverInfo"]["name"], "CloudNSite")
        st, r = self.rpc(at, "tools/list")
        self.assertEqual(len(r["result"]["tools"]), 9)
        st, r = self.rpc(at, "tools/call", {"name": "show_options", "arguments": {}})
        self.assertIn("score_visibility", r["result"]["content"][0]["text"])
        st, r = self.rpc(at, "tools/call", {"name": "get_visibility_questions", "arguments": {"service": "striping", "place": "Atlanta"}})
        self.assertIn("questions", r["result"]["content"][0]["text"])
        st, r = self.rpc(at, "tools/call", {"name": "discovery_guide", "arguments": {}})
        self.assertIn("This one is locked", r["result"]["content"][0]["text"])
        # add as member -> unlocks (config reloads without a restart)
        self.cfgp.write_text(json.dumps({"public_base_url": self.base, "library_dir": str(Path(self.d) / "lib"), "db_path": "t.sqlite3",
                                         "outbox_path": "outbox.jsonl", "members": {"emails": ["pat@example.org"]}}))
        st, r = self.rpc(at, "tools/call", {"name": "discovery_guide", "arguments": {}})
        self.assertIn("Prepare", r["result"]["content"][0]["text"])
        self.assertNotIn("locked", r["result"]["content"][0]["text"])
        # refresh works over HTTP
        st, _, b = self.req("POST", "/token", {"grant_type": "refresh_token", "client_id": cid, "refresh_token": tok["refresh_token"]}, form=True)
        self.assertEqual(st, 200)
        # persistence + CLIs
        out = subprocess.run([sys.executable, "-m", "cns_plugin.server", "--config", str(self.cfgp), "leads"], capture_output=True, text=True,
                             cwd=str(Path(__file__).resolve().parents[1]), timeout=20).stdout
        self.assertIn("pat@example.org,example.org,0,", out)
        self.assertIn("discovery_guide", out)
        out = subprocess.run([sys.executable, "-m", "cns_plugin.server", "--config", str(self.cfgp), "rollup"], capture_output=True, text=True,
                             cwd=str(Path(__file__).resolve().parents[1]), timeout=20).stdout
        self.assertIn("Funnel: sign-ins 1", out)
        self.assertIn("discovery_guide", out)


if __name__ == "__main__":
    unittest.main()
