import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mover import brand, cli, model, platforms, report  # noqa: E402
from mover.targets import Ctx, chatgpt  # noqa: E402

spec = importlib.util.spec_from_file_location("release_check", ROOT / "scripts" / "release_check.py")
release_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_check)

TRICKY = "Line one\r\nLine two with unicode: café — “quotes”\n\n## Reference files\nnot a real section\n  trailing spaces  \n"


def parse_frontmatter(text):
    """Minimal parser: key: "double quoted json string" lines between --- fences."""
    assert text.startswith("---\n")
    head, _, rest = text[4:].partition("\n---\n")
    fm = {}
    for line in head.split("\n"):
        k, _, v = line.partition(": ")
        fm[k] = json.loads(v) if v.startswith('"') else v
    return fm, rest


def make_assistant(folder, **over):
    folder = Path(folder)
    (folder / "knowledge").mkdir(parents=True, exist_ok=True)
    (folder / "openapi").mkdir(exist_ok=True)
    (folder / "knowledge" / "guide.bin").write_bytes(bytes(range(256)) + b"\r\n tail")
    (folder / "openapi" / "api.json").write_text(json.dumps({
        "openapi": "3.0.0", "servers": [{"url": "https://api.example.com"}],
        "paths": {"/items": {"get": {"operationId": "listItems", "summary": "List"}},
                  "/items/{id}": {"delete": {"operationId": "removeItem"}, "post": {"operationId": "makeItem"}}}}))
    a = model.blank("Test Helper", TRICKY)
    a.update(description="Helps with tests.", conversation_starters=["Do a thing", "Do another thing", "Third", "Fourth"],
             knowledge_files=[{"path": "knowledge/guide.bin", "note": "binary guide"}],
             capabilities={"web_search": False, "image_generation": True, "code_execution": False, "canvas": False},
             actions=[{"name": "Item API", "openapi_file": "openapi/api.json", "auth": "oauth", "privacy_url": "https://example.com/p"}],
             model="x-model", shared="public", has_unpublished_draft=True)
    a.update(over)
    (folder / "assistant.json").write_text(json.dumps(a), encoding="utf-8")
    return folder / "assistant.json"


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.src = make_assistant(cls.tmp / "src")
        cls.out = cls.tmp / "dist"
        with redirect_stdout(io.StringIO()):
            assert cli.main(["build", str(cls.src), "--out", str(cls.out)]) == 0
        cls.a, cls.base = model.load(cls.src)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)


class TestVerbatim(Base):
    def test_instructions_byte_identical_in_every_skill_body(self):
        skills = list(self.out.rglob("SKILL.md"))
        self.assertGreaterEqual(len(skills), 6)
        want = TRICKY.encode("utf-8")
        for s in skills:
            data = s.read_bytes()
            body = data.split(b"\n---\n\n", 1)[1]
            self.assertTrue(body.startswith(want + b"\n\n## Reference files\n"), s)

    def test_instructions_in_project_kit_and_gemini_context(self):
        want = TRICKY.encode("utf-8")
        self.assertEqual((self.out / "chatgpt-project" / "instructions.txt").read_bytes(), want)
        self.assertEqual((self.out / "gemini/gemini-cli-extension/GEMINI.md").read_bytes(), want)

    def test_knowledge_files_sha256_identical_everywhere(self):
        want = hashlib.sha256((self.base / "knowledge/guide.bin").read_bytes()).hexdigest()
        copies = list(self.out.rglob("guide.bin"))
        self.assertGreaterEqual(len(copies), 7)
        for c in copies:
            self.assertEqual(hashlib.sha256(c.read_bytes()).hexdigest(), want, c)
        with zipfile.ZipFile(self.out / "claude" / "test-helper.zip") as z:
            self.assertEqual(hashlib.sha256(z.read("test-helper/references/guide.bin")).hexdigest(), want)
            self.assertIn("test-helper/SKILL.md", z.namelist())


class TestFrontmatter(Base):
    def test_frontmatter_parses_and_types(self):
        for s in self.out.rglob("SKILL.md"):
            fm, _ = parse_frontmatter(s.read_text(encoding="utf-8"))
            self.assertIsInstance(fm["name"], str)
            self.assertIsInstance(fm["description"], str)
            self.assertRegex(fm["name"], r"^[a-z0-9-]{1,64}$")
            self.assertLessEqual(len(fm["description"]), 1024)
            self.assertIn("Use when", fm["description"])

    def test_long_description_is_clipped_and_slug_safe(self):
        a = model.blank("Wéird NAME!! " + "x" * 100, "i")
        a["description"] = "d" * 2000
        fm, _ = parse_frontmatter(Ctx(a, self.base).skill.decode())
        self.assertLessEqual(len(fm["description"]), 1024)
        self.assertRegex(fm["name"], r"^[a-z0-9-]{1,64}$")


class TestChatGPT(Base):
    def manifest(self):
        return json.loads((self.out / "chatgpt/plugins/test-helper/plugin.json").read_text())

    def test_manifest_shape_and_limits(self):
        pj = self.manifest()
        self.assertEqual(pj["$schema"], chatgpt.SCHEMA)
        ui = pj["extensions"]["com.openai"]["interface"]
        self.assertLessEqual(len(ui["displayName"]), 30)
        self.assertLessEqual(len(ui["shortDescription"]), 30)
        self.assertLessEqual(len(ui["longDescription"]), 4000)
        self.assertEqual(len(ui["defaultPrompt"]), 3)
        self.assertEqual(ui["defaultPrompt"], self.a["conversation_starters"][:3])

    def test_limits_enforced_on_long_inputs(self):
        a = model.blank("N" * 90, "i")
        a["description"] = "D" * 6000
        a["conversation_starters"] = ["s" * 400] * 6
        ui = chatgpt.manifest(Ctx(a, self.base))["extensions"]["com.openai"]["interface"]
        self.assertLessEqual(len(ui["displayName"]), 30)
        self.assertLessEqual(len(ui["shortDescription"]), 30)
        self.assertLessEqual(len(ui["longDescription"]), 4000)
        self.assertLessEqual(len(ui["defaultPrompt"]), 3)
        self.assertTrue(all(len(p) <= 128 for p in ui["defaultPrompt"]))

    def test_marketplace_points_at_plugin(self):
        mk = json.loads((self.out / "chatgpt/.agents/plugins/marketplace.json").read_text())
        e = mk["plugins"][0]
        self.assertEqual(e["source"], {"source": "local", "path": "./plugins/test-helper"})
        self.assertEqual(e["policy"], {"installation": "AVAILABLE", "authentication": "ON_INSTALL"})

    def test_chatgpt_upload_zip_is_the_plugin_alone(self):
        # ChatGPT's Upload plugin archive refused a zip that also held a marketplace file (2026-12-08).
        import zipfile
        names = zipfile.ZipFile(self.out / "chatgpt/test-helper-chatgpt-upload.zip").namelist()
        self.assertIn("plugin.json", names)
        self.assertTrue(any(n.startswith("skills/") and n.endswith("/SKILL.md") for n in names))
        self.assertFalse([n for n in names if "marketplace" in n or n.startswith((".agents/", ".claude-plugin/"))])

    def test_codex_install(self):
        if not shutil.which("codex"):
            print("SKIP codex install test: codex not on PATH")
            self.skipTest("codex not on PATH")
        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, CODEX_HOME=home)
            root = self.out / "chatgpt"
            for cmd in (["codex", "plugin", "marketplace", "add", str(root)],
                        ["codex", "plugin", "add", "test-helper@test-helper-marketplace"]):
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=env)
                self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-600:])
            self.assertTrue(list(Path(home).glob("plugins/cache/*/test-helper/*/skills/*/SKILL.md")))


class TestClaude(Base):
    def test_claude_plugin_validate(self):
        if not shutil.which("claude"):
            print("SKIP claude plugin validate: claude not on PATH")
            self.skipTest("claude not on PATH")
        r = subprocess.run(["claude", "plugin", "validate", str(self.out / "claude/claude-code")],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-600:])

    def test_gemini_extension_manifest(self):
        j = json.loads((self.out / "gemini/gemini-cli-extension/gemini-extension.json").read_text())
        self.assertEqual(j["contextFileName"], "GEMINI.md")
        self.assertEqual(set(j), {"name", "version", "description", "contextFileName"})


class TestLossReport(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.src = make_assistant(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_actions_and_image_gen_rows(self):
        a, _ = model.load(self.src)
        rep = report.build_report(a, ["claude"])
        rows = {r["feature"]: r for r in rep["targets"]["claude"]["rows"]}
        self.assertEqual(rows["actions"]["status"], "needs-rebuild")
        self.assertEqual(rows["image_generation"]["status"], "lost")
        self.assertIn("actions", rep["targets"]["claude"]["summary"]["needs-rebuild"])

    def test_every_row_has_date_and_source(self):
        rows = [r for t in platforms.TARGET_ROWS.values() for r in t.values()]
        for v in platforms.VENDOR.values():
            rows += v["rows"]
        rows += platforms.LIMITS
        for r in rows:
            self.assertEqual(r["checked"], "2026-12-08")
            if r["source"] is None:  # an unverified figure carries no source and says so
                self.assertIn("unverified", r["note"], r)
            else:
                self.assertTrue(r["source"].startswith("https://"), r)

    def test_vendor_columns_and_ending(self):
        for src, needle in (("chatgpt-gpt", "Custom actions"), ("gemini-gem", "Ask a Gem")):
            a = model.blank("X", "i", src)
            md = report.render_md(report.build_report(a, list(platforms.TARGET_NAMES)))
            self.assertIn(needle, md)
            self.assertTrue(md.rstrip().endswith("Need the lost parts rebuilt? cloudnsite.com/mini-assessment"))
            self.assertIn(brand.HOMEPAGE, md)

    def test_unknown_marked_not_guessed(self):
        md = report.render_md(report.build_report(model.blank("X", "i"), ["cursor"]))
        self.assertIn("unknown", md)

    def test_report_files_written(self):
        out = self.tmp / "o"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["report", str(self.src), "--out", str(out)]), 0)
        self.assertTrue((out / "REPORT.md").is_file())
        json.loads((out / "report.json").read_text())


class TestModel(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.src = make_assistant(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_inventory_lists_every_empty_field(self):
        a = model.blank("X", "i")
        fields = [f for f, _ in model.inventory(a)]
        for f in ("description", "conversation_starters", "knowledge_files", "actions", "model", "shared",
                  "has_unpublished_draft", "capabilities.web_search", "capabilities.canvas"):
            self.assertIn(f, fields)
        a2, _ = model.load(self.src)
        self.assertEqual(model.inventory(a2), [])

    def test_inventory_appears_in_report(self):
        md = report.render_md(report.build_report(model.blank("X", "i"), ["claude"]))
        self.assertIn("- model: not provided", md)

    def test_validation_errors(self):
        for bad in ({"name": ""}, {"instructions": " "}, {"source": "nope"}, {"shared": "everyone"},
                    {"knowledge_files": [{"path": "../x"}]}, {"knowledge_files": [{"path": "missing.txt"}]},
                    {"capabilities": {"web_search": "yes"}},
                    {"actions": [{"name": "A", "openapi_file": "nope.json"}]}):
            make_assistant(self.tmp, **bad)
            with self.assertRaises(ValueError, msg=bad):
                model.load(self.src)

    def test_missing_knowledge_never_builds(self):
        make_assistant(self.tmp, knowledge_files=[{"path": "knowledge/gone.pdf"}])
        with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(cli.main(["build", str(self.src), "--out", str(self.tmp / "o")]), 1)


class TestCliAndActions(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_init_keeps_text_verbatim(self):
        t = self.tmp / "my_helper.txt"
        t.write_bytes(TRICKY.encode("utf-8"))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["init", "--from-text", str(t), "--out", str(self.tmp / "o")]), 0)
        a = json.loads((self.tmp / "o/assistant.json").read_text(encoding="utf-8"))
        self.assertEqual(a["instructions"], TRICKY)
        self.assertEqual(a["name"], "My Helper")
        self.assertTrue((self.tmp / "o/CAPTURE-GUIDE.md").is_file())

    def test_new_interactive(self):
        ins = self.tmp / "i.txt"
        ins.write_text("Be helpful.\n")
        answers = iter(["gemini-gem", "Gem One", "Desc", str(ins), "First starter", "", "y", "", "", "", "", "workspace"])
        with mock.patch("builtins.input", lambda *_: next(answers)), redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["new", "--out", str(self.tmp / "o")]), 0)
        a = json.loads((self.tmp / "o/assistant.json").read_text())
        self.assertEqual((a["source"], a["name"], a["instructions"]), ("gemini-gem", "Gem One", "Be helpful.\n"))
        self.assertEqual(a["conversation_starters"], ["First starter"])
        self.assertIs(a["capabilities"]["web_search"], True)
        self.assertEqual(a["shared"], "workspace")

    def test_actions_outline(self):
        src = make_assistant(self.tmp / "s")
        out = self.tmp / "o"
        with redirect_stdout(io.StringIO()):
            cli.main(["build", str(src), "--targets", "claude", "--out", str(out)])
        txt = (out / "actions/item-api/CONNECTOR-OUTLINE.md").read_text()
        self.assertIn("OUTLINE ONLY - this is not a working connector.", txt)
        self.assertRegex(txt, r"listItems \| GET .*readOnly: true")
        self.assertRegex(txt, r"removeItem \| DELETE .*destructive: true")
        self.assertRegex(txt, r"makeItem \| POST .*destructive: unknown")

    def test_target_selection_and_unknown_target(self):
        src = make_assistant(self.tmp / "s")
        out = self.tmp / "o"
        with redirect_stdout(io.StringIO()):
            cli.main(["build", str(src), "--targets", "copilot,cursor", "--out", str(out)])
        self.assertTrue((out / "copilot/.github/skills/test-helper/SKILL.md").is_file())
        self.assertTrue((out / "cursor/.cursor/skills/test-helper/SKILL.md").is_file())
        self.assertTrue((out / "cursor/.cursor/rules/test-helper.mdc").is_file())
        self.assertFalse((out / "chatgpt").exists())
        with mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(cli.main(["build", str(src), "--targets", "bogus", "--out", str(out)]), 1)

    def test_examples_build(self):
        for ex in ("sample-gpt", "sample-gem"):
            out = self.tmp / ex
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["build", str(ROOT / "examples" / ex), "--out", str(out)]), 0)
            self.assertTrue((out / "REPORT.md").is_file())
            self.assertEqual(release_check.scan_tree(out), [], ex)


class TestReleaseCheck(unittest.TestCase):
    def test_flags_each_class_of_problem(self):
        cases = {"price": "costs $" + "5 a month", "email": "write a@" + "b.com",
                 "home": "see /home/" + "someone/x", "mac": "see /Users/" + "someone/x"}
        for k, text in cases.items():
            self.assertTrue(release_check.scan_text(text), k)

    @unittest.skipUnless(release_check.HAVE_TERMS, "skipped: .release-terms.local absent (private-term tests need it)")
    def test_private_term_flagged_without_printing_it(self):
        term = release_check.BANNED[0]
        hits = release_check.scan_text(f"made by {term}")
        self.assertTrue(hits)
        self.assertFalse(any(term in h.lower() for h in hits))

    def test_missing_terms_file_does_not_exit_at_import_and_main_fails(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "scripts").mkdir()
            shutil.copy(ROOT / "scripts" / "release_check.py", Path(d) / "scripts")  # no terms file beside it
            (Path(d) / "x.md").write_text("fine\n")
            code = ("import importlib.util,sys;"
                    "s=importlib.util.spec_from_file_location('rc','scripts/release_check.py');"
                    "m=importlib.util.module_from_spec(s);s.loader.exec_module(m);"
                    "print('imported',m.HAVE_TERMS);sys.exit(m.main(['x','.']))")
            r = subprocess.run([sys.executable, "-c", code], cwd=d, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)  # public contributors: public checks only, clean -> pass
            self.assertIn("imported False", r.stdout)
            self.assertIn("only the public checks ran", r.stderr)
            strict = code.replace("m.main(['x','.'])", "m.main(['x','.','--require-private'])")
            r = subprocess.run([sys.executable, "-c", strict], cwd=d, capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stderr)  # maintainers: missing private list is a failure
            self.assertIn("did NOT run", r.stderr)

    def test_allows_clean_text_and_support_email(self):
        self.assertEqual(release_check.scan_text("Mail info@cloudnsite.com. Costs nothing. Use $VAR."), [])

    @unittest.skipUnless(release_check.HAVE_TERMS, "skipped: .release-terms.local absent (private-term tests need it)")
    def test_tree_fails_on_planted_term_and_passes_clean(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.md").write_text("fine\n")
            self.assertEqual(release_check.scan_tree(d), [])
            (Path(d) / "b.md").write_text("mentions " + release_check.BANNED[-1] + "\n")
            self.assertTrue(release_check.scan_tree(d))
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(release_check.main(["x", d]), 1)
            self.assertNotIn(release_check.BANNED[-1], out.getvalue().lower())

    def test_wage_band_allowed_price_still_fails(self):
        self.assertEqual(release_check.scan_text("Under $25 an hour, $25 to $50 an hour"), [])
        for t in ("Plan " + "$" + "999 a month", "$25 to $50 an hour then " + "$" + "999", "$" + "999 an hour"):
            self.assertTrue(release_check.scan_text(t), t)

    def test_repo_is_clean(self):
        self.assertEqual(release_check.scan_tree(ROOT), [])

    def test_generated_output_has_no_banned_terms(self):
        with tempfile.TemporaryDirectory() as d:
            src = make_assistant(Path(d) / "s")
            with redirect_stdout(io.StringIO()):
                cli.main(["build", str(src), "--out", str(Path(d) / "o")])
            self.assertEqual(release_check.scan_tree(Path(d) / "o"), [])

    def test_brand_lives_in_brand_py(self):
        self.assertEqual(brand.NAME, "Assistant Mover")
        self.assertEqual(brand.HOMEPAGE, "https://cloudnsite.com/tools/assistant-mover")


if __name__ == "__main__":
    unittest.main()
