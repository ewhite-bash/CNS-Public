import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mover import library  # noqa: E402


def run(*a):
    return subprocess.run([sys.executable, "-m", "mover", *a], cwd=ROOT, capture_output=True, text=True)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.lib = Path(self.t.name) / "lib"

    def test_init_add_list_sync(self):
        self.assertEqual(run("library", "init", str(self.lib)).returncode, 0)
        for f in ("library.json", "context/business.md", "skills"):
            self.assertTrue((self.lib / f).exists(), f)
        r = run("library", "add", str(self.lib), "examples/sample-gpt/assistant.json")
        self.assertEqual(r.returncode, 0, r.stderr)
        sid = r.stdout.split(":")[1].strip()
        sk = self.lib / "skills" / sid
        self.assertTrue((sk / "SKILL.md").is_file())
        self.assertIn("## Business context", (sk / "SKILL.md").read_text())
        self.assertTrue(any((sk / "references").iterdir()))
        idx = json.loads((self.lib / "library.json").read_text())
        self.assertEqual([s["id"] for s in idx["skills"]], [sid])
        self.assertIn(sid, run("library", "list", str(self.lib)).stdout)
        out = Path(self.t.name) / "dist"
        r = run("library", "sync", str(self.lib), "--targets", "all", "--out", str(out))
        self.assertEqual(r.returncode, 0, r.stderr)
        for t in ("chatgpt", "claude", "gemini", "copilot", "cursor"):
            self.assertTrue((out / sid / t).is_dir(), t)
        self.assertTrue(list((out / sid / "claude").glob("*.zip")))
        refs = list((out / sid).rglob("references/business-context.md"))
        self.assertTrue(refs, "business context ships under a distinct name")
        # sync keeps the library SKILL.md text
        built = next((out / sid / "copilot").rglob("SKILL.md")).read_text()
        self.assertIn("## Business context", built)

    def test_add_skill_folder(self):
        library.init(self.lib)
        src = Path(self.t.name) / "mine"
        (src / "references").mkdir(parents=True)
        (src / "SKILL.md").write_text('---\nname: "Quote Writer"\ndescription: "Writes quotes."\n---\n\nWrite a quote.\n')
        (src / "references" / "terms.txt").write_text("net 30")
        self.assertEqual(library.add(self.lib, src), "quote-writer")
        self.assertEqual(library.search(self.lib, "quotes")[0]["id"], "quote-writer")
        self.assertEqual(library.search(self.lib, "zzzz"), [])

    def test_bad_inputs(self):
        self.assertNotEqual(run("library", "list", str(self.lib)).returncode, 0)
        library.init(self.lib)
        self.assertNotEqual(run("library", "add", str(self.lib), "/nonexistent").returncode, 0)
        for bad in ("../x", "..", "a/b", ""):
            with self.assertRaises(ValueError):
                library.read_skill(self.lib, bad)



class TestInitGuard(unittest.TestCase):
    def test_refuses_populated_folder(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "taxes.pdf").write_text("x", encoding="utf-8")
            with self.assertRaises(library.NotEmptyError):
                library.init(d)
            self.assertEqual([p.name for p in Path(d).iterdir()], ["taxes.pdf"])

    def test_force_adds_without_overwriting(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "taxes.pdf").write_text("x", encoding="utf-8")
            library.init(d, allow_nonempty=True)
            self.assertTrue((Path(d) / "library.json").is_file())
            self.assertEqual((Path(d) / "taxes.pdf").read_text(encoding="utf-8"), "x")

    def test_existing_library_reinit_ok(self):
        with tempfile.TemporaryDirectory() as d:
            library.init(d)
            library.init(d)
            self.assertTrue((Path(d) / "library.json").is_file())


if __name__ == "__main__":
    unittest.main()
