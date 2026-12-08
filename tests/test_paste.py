import json, tempfile, unittest
from pathlib import Path
from mover.targets import Ctx
from mover.targets import paste

ROOT = Path(__file__).resolve().parent.parent


class PasteTests(unittest.TestCase):
    def _ctx(self, instructions=None):
        base = ROOT / "examples" / "sample-gpt"
        a = json.loads((base / "assistant.json").read_text())
        if instructions is not None:
            a["instructions"] = instructions
        return Ctx(a, base)

    def test_instructions_verbatim_in_every_pack(self):
        ctx = self._ctx()
        with tempfile.TemporaryDirectory() as d:
            paste.build(ctx, d)
            packs = [p for p in (Path(d) / "paste").glob("*.md") if p.name != "README.md"]
            self.assertEqual(len(packs), len(paste.ASSISTANTS))
            for p in packs:
                self.assertIn(ctx.a["instructions"], p.read_text(), p.name)
            for n, data, _ in ctx.knowledge:
                self.assertEqual((Path(d) / "paste" / "reference-files" / n).read_bytes(), data)

    def test_long_text_is_flagged_never_cut(self):
        long = "Step. " * 600
        ctx = self._ctx(long)
        with tempfile.TemporaryDirectory() as d:
            paste.build(ctx, d)
            t = (Path(d) / "paste" / "chatgpt-custom-instructions.md").read_text()
            self.assertIn("Too long for this box", t)
            self.assertIn(long, t)


if __name__ == "__main__":
    unittest.main()
