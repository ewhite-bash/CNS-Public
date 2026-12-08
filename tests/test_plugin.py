import json, subprocess, sys, unittest, filecmp
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class PluginTests(unittest.TestCase):
    def test_skills_folder_in_sync_with_sources(self):
        for src in list((ROOT / "plugin-skills").iterdir()) + list((ROOT / "starter" / "skills").iterdir()):
            dst = ROOT / "skills" / src.name
            self.assertTrue((dst / "SKILL.md").exists(), f"run scripts/build_plugin.py: {src.name} missing")
            self.assertEqual((src / "SKILL.md").read_bytes(), (dst / "SKILL.md").read_bytes(), src.name)

    def test_manifests_agree_and_respect_limits(self):
        claude = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
        oa = json.loads((ROOT / "plugin.json").read_text())
        gem = json.loads((ROOT / "gemini-extension.json").read_text())
        self.assertEqual({claude["name"], oa["name"], gem["name"]}, {"assistant-mover"})
        self.assertEqual({claude["version"], oa["version"], gem["version"]}, {claude["version"]})
        ui = oa["extensions"]["com.openai"]["interface"]
        self.assertLessEqual(len(ui["displayName"]), 30)
        self.assertLessEqual(len(ui["shortDescription"]), 30)
        self.assertLessEqual(len(ui["longDescription"]), 4000)
        self.assertLessEqual(len(ui["defaultPrompt"]), 3)

    def test_every_skill_frontmatter(self):
        for d in (ROOT / "skills").iterdir():
            t = (d / "SKILL.md").read_text()
            self.assertTrue(t.startswith("---\n"), d.name)
            fm = t.split("---\n")[1]
            self.assertIn(f'name: "{d.name}"', fm)
            desc = [l for l in fm.splitlines() if l.startswith("description: ")][0][len("description: "):]
            self.assertTrue(desc.startswith('"') and desc.endswith('"'), d.name)
            self.assertLessEqual(len(desc) - 2, 1024, d.name)
            self.assertIn("Use when", desc, d.name)


    def test_upload_zips(self):
        import tempfile, zipfile
        sys.path.insert(0, str(ROOT / "scripts"))
        import build_plugin
        with tempfile.TemporaryDirectory() as d:
            build_plugin.build_zips(d)
            gpt = zipfile.ZipFile(Path(d) / "assistant-mover-chatgpt-plugin.zip").namelist()
            cl = zipfile.ZipFile(Path(d) / "assistant-mover-claude-plugin.zip").namelist()
        n = len(list((ROOT / "skills").glob("*/SKILL.md")))
        self.assertEqual(gpt[0], "plugin.json")
        self.assertFalse([x for x in gpt if x.startswith((".agents/", ".claude-plugin/"))])
        self.assertEqual(len([x for x in gpt if x.endswith("/SKILL.md")]), n)
        self.assertIn(".claude-plugin/plugin.json", cl)
        self.assertEqual(len([x for x in cl if x.endswith("/SKILL.md")]), n)

if __name__ == "__main__":
    unittest.main()
