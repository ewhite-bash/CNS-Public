import unittest
import datetime, json, socket, sys, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cns_aeo_ready import checker, fixes, mcp_server, readiness, safe_fetch  # noqa: E402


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


HOME = ('<html><head><title>Acme Plumbing | Plumbers in Atlanta, GA</title><meta name="description" content="Acme Plumbing repairs drains and water heaters for homes across metro Atlanta.">'
        '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Plumber","name":"Acme Plumbing LLC","url":"https://acme.test/","telephone":"404-555-0100",'
        '"foundingDate":"2015","dateModified":"2026-12-01","sameAs":["https://www.yelp.com/biz/acme","https://www.facebook.com/acme"],'
        '"founder":{"@type":"Person","name":"Pat Doe"},"address":{"@type":"PostalAddress","streetAddress":"12 Peachtree Street","addressLocality":"Atlanta","addressRegion":"GA","postalCode":"30303"}}</script></head>'
        '<body><h1>Plumbers in Atlanta</h1><a href="/about">About</a><a href="/faq">FAQ</a><a href="https://sos.ga.gov/x">License lookup</a><p>Call (404) 555-0100. Licensed.</p><p>' + "We fix drains. " * 120 + '</p></body></html>')
ABOUT = '<html><body><h1>About</h1><p>Founded in 2015. Call (404) 555-0100. 12 Peachtree Street, Atlanta, GA 30303</p></body></html>'
FAQ = '<html><head><script type="application/ld+json">{"@type":"FAQPage"}</script></head><body><h1>FAQ</h1><p>Call (404) 555-0100</p></body></html>'
SITE = {"/": HOME, "/about": ABOUT, "/faq": FAQ, "/robots.txt": "User-agent: *\nDisallow: /api/\nSitemap: https://acme.test/sitemap.xml",
        "/llms.txt": "# Acme Plumbing\n> Plumbers in Atlanta, serving the metro area.", "/sitemap.xml": "<urlset><url><loc>https://acme.test/</loc><lastmod>2026-12-01</lastmod></url></urlset>"}
DAY = datetime.date(2026, 12, 22)


class Fake:
    def __init__(self, fail=(), **over):
        self.site, self.fail = dict(SITE, **{"/" + k.replace("_", "."): v for k, v in over.items()}), fail

    def get(self, u):
        p = u.split("acme.test")[1] or "/"
        if p in self.fail:
            raise safe_fetch.FetchError("could not fetch (TimeoutError)")
        b = self.site.get(p)
        return {"url": u, "status": 200 if b else 404, "content_type": "text/plain" if p.endswith("txt") else "text/html", "body": b or "", "truncated": False}


def run(fail=(), home=None, **over):
    f = Fake(fail, **over)
    if home is not None:
        f.site["/"] = home
    return readiness.score(readiness.gather("https://acme.test/", f), DAY)


class Readiness(unittest.TestCase):
    def test_weights(self):
        self.assertEqual([w for _, _, w in readiness.AREAS], [20, 20, 15, 15, 15, 10, 5])

    def test_perfect_and_private_paths_cost_nothing(self):
        r = run()
        self.assertEqual((r["score"], r["problems"], r["not_checked"]), (100, [], []))
        self.assertTrue(any("/api/" in n for n in r["notes"]))

    def test_every_lost_point_is_explained(self):
        """The rule this file exists for: no deduction without a reason, evidence, a page and a way back."""
        cases = [run(), run(home="<html><body>hi</body></html>"), run(robots_txt="User-agent: *\nDisallow: /"), run(llms_txt=None, sitemap_xml=None),
                 run(about=ABOUT.replace("0100", "0199").replace("2015", "2011").replace("30303", "30309")), run(fail=("/robots.txt", "/about"))]
        for r in cases:
            got, mx = sum(a["points"] for a in r["areas"]), sum(a["checked"] for a in r["areas"])
            self.assertAlmostEqual(sum(p["points_lost"] for p in r["problems"]), mx - got, delta=0.3)
            self.assertEqual(mx + sum(n["points_left_out"] for n in r["not_checked"]), 100)
            for p in r["problems"]:
                for k in ("whats_wrong", "evidence", "where", "how_to_recover"):
                    self.assertTrue(p[k], (p["check"], k))
            self.assertEqual(r["score"] == 100, not r["problems"])

    def test_svg_title_ignored(self):
        p = readiness.read_page({"url": "https://acme.test/", "body": "<title>Acme</title><svg><title>Icon</title></svg>"})
        self.assertEqual(p["title"], "Acme")

    def test_blocked_crawlers(self):
        r = run(robots_txt="User-agent: GPTBot\nDisallow: /\n\nUser-agent: PerplexityBot\nDisallow: /about\n")
        st = {c["crawler"]: c["robots_txt"] for c in r["ai_crawlers"]}
        self.assertEqual((st["GPTBot"], st["PerplexityBot"], st["ClaudeBot"]), ("blocked", "blocked on key pages", "allowed"))
        self.assertEqual([(p["check"], p["points_lost"]) for p in r["problems"]], [("AI search crawlers allowed", 1), ("AI training crawlers allowed", 1)])

    def test_contradictions(self):
        r = run(about=ABOUT.replace("0100", "0199").replace("2015", "2011").replace("30303", "30309"))
        self.assertEqual({p["check"] for p in r["problems"]}, {"Same phone everywhere", "Same address everywhere", "Same founding year"})
        self.assertIn("(404) 555-0199 on https://acme.test/about", next(p["evidence"] for p in r["problems"] if "phone" in p["check"]))

    def test_unreadable_is_not_a_fail(self):
        r = run(fail=("/robots.txt", "/about", "/faq"))
        self.assertIn("Same facts on every page", {n["check"] for n in r["not_checked"]})
        self.assertNotIn("About page", {p["check"] for p in r["problems"]})
        self.assertFalse(readiness.check("https://acme.test/", Fake(("/",)))["ok"])

    def test_no_false_contradictions(self):
        two = ABOUT.replace("12 Peachtree Street, Atlanta, GA 30303", "12 Oak Avenue, Marietta, GA 30060")      # same house number, other street
        r = run(about=two)
        self.assertEqual(r["problems"], [])
        self.assertTrue(any("More than one street address" in n for n in r["notes"]))

    def test_unread_sitemap_and_broken_about(self):
        r = run(fail=("/sitemap.xml",), home=HOME.replace('"dateModified":"2026-12-01",', ""))
        self.assertEqual((r["problems"], [n["check"] for n in r["not_checked"]]), ([], ["Recent updates"]))
        r = run(about=None, home=HOME.replace('"/faq"', '"/facts"'))
        self.assertIn("The link to the about page is broken.", [p["whats_wrong"] for p in r["problems"]])
        self.assertTrue(r["partial"] and "left out" in r["score_math"])

    def test_can_fetch(self):
        g = checker.parse_robots("User-agent: *\nDisallow: /\nAllow: /pub\nDisallow: /pub/x$\n")
        self.assertEqual([readiness.can_fetch(g, "GPTBot", p) for p in ("/", "/pub", "/pub/x", "/pub/xy")], [False, True, False, True])


class Scorer(unittest.TestCase):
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

