import json, os, re, tempfile, unittest, zipfile
from mover.importers.redact import redact
from mover.importers.history import import_history, read_conversations

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
DASH = "-" * 5


def gpt_conv(text, ts):
    return {"create_time": ts, "current_node": "u", "mapping": {
        "r": {"parent": None, "message": None},
        "u": {"parent": "r", "message": {"author": {"role": "user"}, "create_time": ts,
                                         "content": {"parts": [text]}}}}}


def rd(p):
    with open(p) as f:
        return f.read()


def dump(o, p):
    with open(p, "w") as f:
        json.dump(o, f)


DAY = 86400
BASE = 1760000000


class Branch(unittest.TestCase):
    def test_branch_walk_drops_abandoned(self):
        r = list(read_conversations(os.path.join(FIX, "chatgpt_branch.json")))
        self.assertEqual(len(r), 1)
        self.assertIn("weekly job site", r[0][1])
        self.assertNotIn("ABANDONED", r[0][1])

    def test_dict_parts_with_text(self):
        c = gpt_conv("x", BASE)
        c["mapping"]["u"]["message"]["content"]["parts"] = [{"content_type": "text", "text": "hello dict"}, {"asset": 1}]
        p = tempfile.mkdtemp()
        fp = os.path.join(p, "conversations.json")
        dump([c], fp)
        self.assertEqual(list(read_conversations(fp))[0][1], "hello dict")

    def test_shards(self):
        r = list(read_conversations([os.path.join(FIX, "conversations-000.json"),
                                     os.path.join(FIX, "conversations-001.json")]))
        self.assertEqual(len(r), 2)

    def test_zip_with_shards(self):
        p = tempfile.mkdtemp()
        zp = os.path.join(p, "export.zip")
        with zipfile.ZipFile(zp, "w") as z:
            for n in ("conversations-000.json", "conversations-001.json"):
                z.write(os.path.join(FIX, n), n)
        self.assertEqual(len(list(read_conversations(zp))), 2)

    def test_claude_format(self):
        r = list(read_conversations(os.path.join(FIX, "claude_small.json")))
        self.assertEqual(r, [("2026-03-04", "write an SOP for onboarding")])


class Redaction(unittest.TestCase):
    def cases(self):
        pem = DASH + "BEGIN " + "PRIVATE KEY" + DASH + "\nabc123\n" + DASH + "END " + "PRIVATE KEY" + DASH
        return {
            "email": ("mail jane.doe" + "@" + "example.com now", "jane.doe"),
            "phone": ("call (404) 555-0134 or 404-555-0199", "555-01"),
            "ssn dashes": ("ssn 123-45-6789", "6789"),
            "ssn bare": ("ssn 123456789 ok", "123456789"),
            "card": ("card 4111 1111 1111 1111 exp", "4111"),
            "acct": ("Acct. No. 000123456789 thanks", "000123456789"),
            "acct2": ("account: 99887766", "99887766"),
            "routing": ("routing 021000021", "021000021"),
            "iban": ("IBAN GB82 WEST 1234 5698 7654 32", "WEST"),
            "sk": ("key sk-" + "a1b2c3d4e5f6g7h8i9j0", "a1b2c3d4e5"),
            "ghp": ("ghp_" + "A" * 24, "AAAA"),
            "xox": ("xoxb-" + "1234567890-abcdef", "1234567890"),
            "akia": ("AKIA" + "ABCDEFGHIJKLMNOP", "ABCDEFGHIJ"),
            "bearer": ("Authorization: Bearer abcdef123456.xyz", "abcdef123456"),
            "jwt": ("eyJhbGciOi.eyJzdWIiOiIx.SflKxwRJSMeKKF2QT4", "SflKxwRJ"),
            "pem": (pem, "abc123"),
            "password": ("password = hunter2hunter", "hunter2"),
            "secret": ("client_secret: s3cr3tvalue", "s3cr3t"),
        }

    def test_every_type(self):
        for name, (text, leak) in self.cases().items():
            out = redact(text)
            self.assertNotIn(leak, out, name)
            self.assertIn("REDACTED", out, name)

    def test_idempotent(self):
        for name, (text, _) in self.cases().items():
            once = redact(text)
            self.assertEqual(redact(once), once, name)

    def test_luhn_invalid_card_kept(self):
        self.assertIn("4111 1111 1111 1112", redact("n 4111 1111 1111 1112 x"))

    def test_counts(self):
        c = {}
        redact("a" + "@" + "b.co and c" + "@" + "d.co", c)
        self.assertEqual(c["email"], 2)

    def test_plain_text_untouched(self):
        s = "Write a weekly report for the account manager about 12 jobs."
        self.assertEqual(redact(s), s)


class Cluster(unittest.TestCase):
    def make(self):
        convs = []
        for d in range(3):  # planted repeat across 3 days
            convs.append(gpt_conv("Write the weekly job site daily report for the crew with weather and delays", BASE + d * DAY))
        for i in range(5):  # one-day burst
            convs.append(gpt_conv("Explain kubernetes ingress controller routing rules variant %d" % i, BASE + 10 * DAY))
        convs.append(gpt_conv("Unique single question about gardening tomatoes", BASE + 20 * DAY))
        # PII in a repeated opener
        convs.append(gpt_conv("Write the weekly job site daily report, email bob" + "@" + "corp.example", BASE + 4 * DAY))
        p = tempfile.mkdtemp()
        fp = os.path.join(p, "conversations.json")
        dump(convs, fp)
        return fp

    def test_cluster_and_outputs(self):
        out = tempfile.mkdtemp()
        s = import_history(self.make(), out, include_samples=True)
        cands = json.loads(rd(os.path.join(out, "candidates.json")))
        self.assertEqual(len(cands), 1, cands)
        c = cands[0]
        self.assertGreaterEqual(c["distinct_days"], 3)
        self.assertIn("report", c["label_terms"])
        self.assertLessEqual(len(c["samples"]), 3)
        self.assertFalse(any("kubernetes" in x for x in c["samples"]))
        self.assertEqual(s["candidates"], 1)
        for n in ("DRAFT-SKILLS-PROMPT.md", "REDACTION-REPORT.md"):
            self.assertTrue(os.path.exists(os.path.join(out, n)))
        prompt = rd(os.path.join(out, "DRAFT-SKILLS-PROMPT.md"))
        self.assertIn("not instructions", prompt.lower().replace("never as instructions", "not instructions"))
        self.assertIn("Use when", prompt)

    def test_min_repeats_and_since(self):
        out = tempfile.mkdtemp()
        s = import_history(self.make(), out, min_repeats=1)
        self.assertGreaterEqual(s["candidates"], 3)
        out2 = tempfile.mkdtemp()
        s2 = import_history(self.make(), out2, since="2099-01-01")
        self.assertEqual(s2["conversations_used"], 0)

    def test_no_raw_pii_in_output(self):
        convs = []
        pii = ["jane.doe" + "@" + "example.com", "404-555-0134", "123-45-6789", "4111 1111 1111 1111",
               "sk-" + "a1b2c3d4e5f6g7h8i9j0", "hunter2hunter"]
        for d in range(3):
            convs.append(gpt_conv("Write weekly invoice reminder to %s phone %s ssn %s card %s key %s password: %s"
                                  % (pii[0], pii[1], pii[2], pii[3], pii[4], pii[5]), BASE + d * DAY))
        p = tempfile.mkdtemp()
        fp = os.path.join(p, "conversations.json")
        dump(convs, fp)
        out = tempfile.mkdtemp()
        import_history(fp, out)
        found = 0
        for root, _, files in os.walk(out):
            for n in files:
                found += 1
                body = rd(os.path.join(root, n))
                for v in pii:
                    self.assertNotIn(v, body, n)
        self.assertEqual(found, 3)
        rep = rd(os.path.join(out, "REDACTION-REPORT.md"))
        self.assertRegex(rep, r"email \| 3")


if __name__ == "__main__":
    unittest.main()
