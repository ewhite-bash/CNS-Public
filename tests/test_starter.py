import json, re, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import release_check  # noqa: E402

START = ROOT / "starter"
SECTIONS = ["## What you need from the user", "## Steps", "## Output format", "## Quality checks", "## Approval"]
IDS = ["estimate-and-proposal-writer", "change-order-letter", "job-site-daily-report", "rfp-bid-summary", "sop-writer",
       "meeting-to-action-items", "customer-reply-drafter", "invoice-follow-up", "weekly-client-update", "hiring-post-writer"]


def parse(text):
    m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    assert m, "no frontmatter"
    fm = {}
    for line in m.group(1).splitlines():
        k, v = line.split(": ", 1)
        assert v.startswith('"') and v.endswith('"'), f"{k} not quoted"
        fm[k] = json.loads(v)
    return fm, m.group(2)


class StarterTests(unittest.TestCase):
    def test_index(self):
        lib = json.loads((START / "library.json").read_text())
        self.assertEqual(lib["name"], "Starter pack")
        self.assertEqual([s["id"] for s in lib["skills"]], IDS)
        self.assertTrue((START / "context" / "business.md").exists())

    def test_context_placeholders(self):
        t = (START / "context" / "business.md").read_text()
        for f in ["Company name", "services", "Service area", "Tone", "Standard terms", "Signature"]:
            line = next(l for l in t.splitlines() if f.lower() in l.lower() and l.startswith("- "))
            self.assertRegex(line, r"\[[^\]]+\]")

    def test_skills(self):
        dirs = sorted(p.name for p in (START / "skills").iterdir() if p.is_dir())
        self.assertEqual(dirs, sorted(IDS))
        for i in IDS:
            with self.subTest(skill=i):
                fm, body = parse((START / "skills" / i / "SKILL.md").read_text())
                self.assertEqual(set(fm), {"name", "description"})
                self.assertEqual(fm["name"], i)
                self.assertLessEqual(len(fm["description"]), 1024)
                self.assertIn("Use when", fm["description"])
                for s in SECTIONS:
                    self.assertIn(s, body)
                self.assertIn("draft", body.split("## Approval")[1].lower())
                for r in ("example-input.md", "checklist.md"):
                    self.assertTrue((START / "skills" / i / "references" / r).is_file())

    def test_no_dollar_digit(self):
        for p in START.rglob("*"):
            if p.is_file():
                self.assertIsNone(re.search(r"\$\s?\d", p.read_text()), p)

    def test_release_screen(self):
        hits = release_check.scan_tree(START)
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
