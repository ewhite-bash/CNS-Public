import unittest
import json, socket, sys, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cns_aeo_ready import checker, fixes, mcp_server, safe_fetch  # noqa: E402


def gai(ip):
    return lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]


class Ssrf(unittest.TestCase):
    def refused(self, url):
        with self.assertRaises(safe_fetch.Refused):
            safe_fetch.check_url(url)

    def test_literals(self):
        for u in ["http://127.0.0.1/", "http://10.1.2.3/", "http://169.254.169.254/latest/meta-data/", "http://[::1]/",
                  "http://192.168.0.1/", "http://172.16.0.5/", "http://0.0.0.0/", "http://100.64.0.1/", "http://224.0.0.1/",
                  "http://[::ffff:10.0.0.1]/", "http://[fe80::1]/", "http://[fd00:ec2::254]/", "http://[fc00::1]/", "http://240.0.0.1/"]:
            self.refused(u)

    def test_scheme_port_userinfo(self):
        for u in ["ftp://example.com/", "file:///etc/passwd", "http://example.com:8080/", "https://example.com:22/",
                  "https://user:pw@example.com/", "", "gopher://x"]:
            self.refused(u)

    def test_hostname_resolving_private(self):
        for ip in ("10.0.0.7", "127.0.0.1", "169.254.169.254"):
            with mock.patch("socket.getaddrinfo", gai(ip)):
                self.refused("https://evil.example.com/")

    def test_mixed_resolution_refused(self):
        def g(h, p, *a, **k):
            return [(2, 1, 6, "", ("93.184.216.34", p)), (2, 1, 6, "", ("10.0.0.1", p))]
        with mock.patch("socket.getaddrinfo", g):
            self.refused("https://rebind.example.com/")

    def test_public_ok(self):
        with mock.patch("socket.getaddrinfo", gai("93.184.216.34")):
            s, h, p, path, ips = safe_fetch.check_url("example.com/a?b=1")
        self.assertEqual((s, h, p, path, ips), ("https", "example.com", 443, "/a?b=1", ["93.184.216.34"]))

    def test_redirect_to_private_refused_and_budget(self):
        calls = []

        class FakeResp:
            status = 302
            def getheader(self, n): return "http://10.0.0.1/x" if n == "Location" else None
            def read(self, n=0): return b""

        class FakeConn:
            def request(self, *a, **k): calls.append(1)
            def getresponse(self): return FakeResp()
            def close(self): pass
        with mock.patch("socket.getaddrinfo", gai("93.184.216.34")), mock.patch.object(safe_fetch, "_conn", lambda *a: FakeConn()):
            with self.assertRaises(safe_fetch.Refused):
                safe_fetch.Fetcher().get("https://example.com/")
        self.assertEqual(len(calls), 1)

    def test_max_redirects(self):
        class R:
            status = 301
            def getheader(self, n): return "https://example.com/n" if n == "Location" else None
            def read(self, n=0): return b""

        class C:
            def request(self, *a, **k): pass
            def getresponse(self): return R()
            def close(self): pass
        with mock.patch("socket.getaddrinfo", gai("93.184.216.34")), mock.patch.object(safe_fetch, "_conn", lambda *a: C()):
            with self.assertRaises(safe_fetch.FetchError):
                safe_fetch.Fetcher().get("https://example.com/")


GOOD = {"https": True, "crawlers": [{"crawler": c, "status": "allowed"} for c, _ in checker.AI_CRAWLERS],
        "llms_txt_present": True, "llms_txt_valid": True, "jsonld_blocks": 1, "jsonld_types": ["LocalBusiness", "FAQPage"],
        "has_business_schema": True, "has_faq_schema": True, "title": "T", "meta_description": "D",
        "phones_found": ["(404) 555-0100"], "addresses_found": ["1 Main St"], "faq_on_page": True,
        "about_or_facts_link": "https://x/about", "sitemap_present": True}


class Scorer(unittest.TestCase):
    def test_perfect(self):
        r = checker.score(GOOD)
        self.assertEqual(r["score"], 100)
        self.assertEqual(r["top_fixes"], [])
        self.assertEqual(sum(b["max"] for b in r["breakdown"]), 100)

    def test_empty(self):
        r = checker.score({"crawlers": [{"crawler": c, "status": "blocked"} for c, _ in checker.AI_CRAWLERS]})
        self.assertEqual(r["score"], 0)
        self.assertEqual(len(r["top_fixes"]), 3)

    def test_partial_and_blocked(self):
        f = dict(GOOD, llms_txt_present=False, llms_txt_valid=False)
        f["crawlers"] = [dict(c, status="blocked") if c["crawler"] == "GPTBot" else c for c in GOOD["crawlers"]]
        r = checker.score(f)
        self.assertEqual(r["score"], 100 - 15 - 2)
        self.assertTrue(any("llms.txt" in x for x in r["top_fixes"]))

    def test_robots_parser(self):
        g = checker.parse_robots("User-agent: *\nAllow: /\n\nUser-agent: GPTBot\nUser-agent: CCBot\nDisallow: /\n\nUser-agent: ClaudeBot\nDisallow: /private\n")
        self.assertEqual(checker.crawler_status(g, "GPTBot")[0], "blocked")
        self.assertEqual(checker.crawler_status(g, "CCBot")[0], "blocked")
        self.assertEqual(checker.crawler_status(g, "ClaudeBot")[0], "blocked_partly")
        self.assertEqual(checker.crawler_status(g, "PerplexityBot")[0], "allowed")
        g2 = checker.parse_robots("User-agent: *\nDisallow: /\n")
        self.assertEqual(checker.crawler_status(g2, "GPTBot")[0], "blocked")

    def test_collect_from_fake_site(self):
        html = ('<html><head><title>Acme Plumbing</title><meta name="description" content="Plumbers in Atlanta">'
                '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Plumber","telephone":"404-555-0100"}</script></head>'
                '<body><h2>Frequently asked questions</h2><a href="/about-us">About</a><p>Call (404) 555-0100. 12 Peachtree Street, Atlanta, GA 30303</p></body></html>')

        class F:
            def get(self, u):
                body = {"/": html, "/robots.txt": "User-agent: GPTBot\nDisallow: /\nSitemap: https://acme.test/sitemap.xml",
                        "/llms.txt": "# Acme\n> Plumbers in Atlanta, serving the metro area."}.get(u.split("acme.test")[1] or "/")
                if body is None:
                    return {"url": u, "status": 404, "content_type": "text/html", "body": "", "truncated": False}
                return {"url": u, "status": 200, "content_type": "text/plain" if u.endswith("txt") else "text/html", "body": body, "truncated": False}
        f = checker.collect("https://acme.test/", F())
        self.assertTrue(f["has_business_schema"] and f["llms_txt_valid"] and f["faq_on_page"] and f["sitemap_present"])
        self.assertEqual(f["phones_found"], ["(404) 555-0100"])
        self.assertEqual(len(f["addresses_found"]), 1)
        self.assertEqual([c["status"] for c in f["crawlers"]][0], "blocked")
        self.assertTrue(f["about_or_facts_link"].endswith("/about-us"))


class Fixes(unittest.TestCase):
    def test_placeholders_not_invented(self):
        r = fixes.generate("acme.test", "Acme")
        self.assertIn("[ADD:", r["llms_txt"]["content"])
        self.assertIn("[ADD:", r["json_ld"]["code"])
        self.assertEqual(len(r["faq_starters"]), 5)
        self.assertTrue(r["llms_txt"]["content"].startswith("# Acme"))

    def test_uses_given_facts(self):
        r = fixes.generate("https://acme.test", "Acme", None, phone="404-555-0100", services=["Drain repair"], business_type="plumber")
        self.assertIn("404-555-0100", r["llms_txt"]["content"])
        self.assertIn('"LocalBusiness"', r["json_ld"]["code"])
        self.assertIn("Drain repair", r["llms_txt"]["content"])


class Rpc(unittest.TestCase):
    def rpc(self, method, params=None, i=1):
        return mcp_server.process(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params or {}}))

    def test_basics(self):
        self.assertEqual(self.rpc("ping")["result"], {})
        self.assertEqual({t["name"] for t in self.rpc("tools/list")["result"]["tools"]}, {"check_site", "generate_fixes", "get_aeo_offer"})
        self.assertIn("aeo_check", json.dumps(self.rpc("prompts/list")))
        self.assertIn("cloudnsite.com/mini-assessment", json.dumps(self.rpc("tools/call", {"name": "get_aeo_offer"})))
        self.assertIn("error", self.rpc("tools/call", {"name": "check_site", "arguments": {}}))

    def test_check_site_refuses_private(self):
        r = self.rpc("tools/call", {"name": "check_site", "arguments": {"url": "http://169.254.169.254/"}})["result"]
        self.assertTrue(r["isError"])


if __name__ == "__main__":
    unittest.main()


class BlockedHostTest(unittest.TestCase):
    def test_own_host_blocked(self):
        from cns_aeo_ready import safe_fetch
        safe_fetch.BLOCKED_IPS.add("93.184.216.34")
        try:
            self.assertFalse(safe_fetch.ip_allowed("93.184.216.34"))
            self.assertTrue(safe_fetch.ip_allowed("93.184.216.35"))
        finally:
            safe_fetch.BLOCKED_IPS.discard("93.184.216.34")

