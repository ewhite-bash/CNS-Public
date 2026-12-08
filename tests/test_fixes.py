"""Regression tests for the reviewed defects (each fails on the old code)."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mover import cli, library, model, platforms, skill  # noqa: E402
from mover.importers.redact import redact  # noqa: E402
from mover.importers import history  # noqa: E402
from mover.targets import fresh, MARKER  # noqa: E402

SAMPLE = ROOT / "examples" / "sample-gpt"


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Redaction(unittest.TestCase):
    def test_positive(self):
        key = "AI" + "za" + "A" * 35
        pat = "github" + "_pat_" + "a1b2c3d4" * 3
        cases = [
            ("+44 20 7946 0958", "[REDACTED-PHONE]"), ("07700 900123", "[REDACTED-PHONE]"),
            ("4045550100", "[REDACTED-PHONE]"), ("GB82 WEST 1234 5698 7654 32", "[REDACTED-IBAN]"),
            ("DE89370400440532013000", "[REDACTED-IBAN]"), ("FR1420041010050500013M02606", "[REDACTED-IBAN]"),
            ("123 45 6789", "[REDACTED-SSN]"), ("password is hunter2", "password is [REDACTED-SECRET]"),
            ("pw: abc123", "pw: [REDACTED-SECRET]"), ("passcode is 4821", "passcode is [REDACTED-SECRET]"),
            (key, "[REDACTED-KEY]"), (pat, "[REDACTED-KEY]"),
            ("Authorization: Basic dXNlcjpwYXNzd29yZA==", "Authorization: Basic [REDACTED-TOKEN]"),
        ]
        for text, want in cases:
            got = redact("x " + text + " y")
            self.assertEqual(got, "x " + want + " y", text)
            self.assertEqual(redact(got), got, "idempotent: " + text)

    def test_iban_with_trailing_caps_word(self):
        self.assertEqual(redact("pay GB82 WEST 1234 5698 7654 32 THANKS"), "pay [REDACTED-IBAN] THANKS")

    def test_negative_ordinary_numbers_survive(self):
        for t in ["On 2024-03-15 we paid " + "$" + "1,234,567.89", "20240315", "In 2023 and 2024 we sold 12 units",
                  "call 3 times, +5 points, +1.5 to +2.5", "epoch 1700000000", "price " + "$" + "4045550100",
                  "version 1.2.3 build 4567", "GB82 is a code", "the password is required", "ISO 8601 and 27001",
                  "Order 12 34 56", "3 45 6789 units"]:
            self.assertEqual(redact(t), t, t)

    def test_bad_iban_checksum_kept(self):
        t = "GB00 WEST 1234 5698 7654 32"
        self.assertEqual(redact(t), t)


class Samples(unittest.TestCase):
    def _convs(self):
        def conv(text, ts):
            return {"create_time": ts, "current_node": "u", "mapping": {
                "r": {"parent": None, "message": None},
                "u": {"parent": "r", "message": {"author": {"role": "user"}, "create_time": ts,
                                                 "content": {"parts": [text]}}}}}
        # "zelda" appears in one conversation only (a name); "invoice" repeats
        return [conv("Draft the weekly invoice reminder for client zelda", 1760000000),
                conv("Draft the weekly invoice reminder for client followup", 1760000000 + 86400),
                conv("Draft the weekly invoice reminder for client", 1760000000 + 2 * 86400)]

    def test_label_terms_need_two_conversations_and_samples_off_by_default(self):
        with tempfile.TemporaryDirectory() as d:
            fp = os.path.join(d, "conversations.json")
            json.dump(self._convs(), open(fp, "w"))
            history.import_history(fp, os.path.join(d, "o"))
            c = json.load(open(os.path.join(d, "o", "candidates.json")))[0]
            self.assertNotIn("zelda", c["label_terms"])
            self.assertNotIn("followup", c["label_terms"])
            self.assertIn("invoice", c["label_terms"])
            self.assertNotIn("samples", c)
            history.import_history(fp, os.path.join(d, "o2"), include_samples=True)
            self.assertIn("samples", json.load(open(os.path.join(d, "o2", "candidates.json")))[0])

    def test_cli_flag(self):
        with tempfile.TemporaryDirectory() as d:
            fp = os.path.join(d, "conversations.json")
            json.dump(self._convs(), open(fp, "w"))
            code, _, _ = run_cli("history", fp, "--out", os.path.join(d, "o"), "--include-samples")
            self.assertEqual(code, 0)
            self.assertIn("samples", json.load(open(os.path.join(d, "o", "candidates.json")))[0])


class Fresh(unittest.TestCase):
    def test_never_deletes_foreign_folder(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "out"
            (out / "paste").mkdir(parents=True)
            keep = out / "paste" / "my-notes.txt"
            keep.write_text("mine")
            code, _, err = run_cli("build", str(SAMPLE), "--targets", "paste", "--out", str(out))
            self.assertEqual(code, 1)
            self.assertIn("not created by this tool", err)
            self.assertEqual(keep.read_text(), "mine")

    def test_rebuild_clears_own_output_and_marker_present(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "out"
            self.assertEqual(run_cli("build", str(SAMPLE), "--targets", "paste", "--out", str(out))[0], 0)
            self.assertTrue((out / "paste" / MARKER).is_file())
            stale = out / "paste" / "stale.txt"
            stale.write_text("x")
            self.assertEqual(run_cli("build", str(SAMPLE), "--targets", "paste", "--out", str(out))[0], 0)
            self.assertFalse(stale.exists())

    def test_empty_existing_folder_ok(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "e").mkdir()
            fresh(Path(d) / "e")
            self.assertTrue((Path(d) / "e" / MARKER).is_file())


class Slugs(unittest.TestCase):
    def test_non_latin_unique_and_stable(self):
        a, b = model.slugify("日本語アシスタント"), model.slugify("Ассистент")
        self.assertNotEqual(a, b)
        self.assertTrue(a.startswith("assistant-") and b.startswith("assistant-"))
        self.assertEqual(a, model.slugify("日本語アシスタント"))
        self.assertEqual(model.slugify("Café Menu"), "cafe-menu")
        self.assertEqual(model.slugify("!!!").split("-")[0], "assistant")

    def test_add_never_overwrites_different_skill(self):
        with tempfile.TemporaryDirectory() as d:
            lib = Path(d) / "lib"
            library.init(lib)
            for n, body in (("Mine", "A"), ("mine", "B")):
                src = Path(d) / n
                src.mkdir()
                (src / "SKILL.md").write_text(f'---\nname: "{n}"\ndescription: "d"\n---\n\n{body}\n')
                if body == "A":
                    library.add(lib, src)
                else:
                    with self.assertRaises(ValueError):
                        library.add(lib, src)
                    self.assertIn("A", (lib / "skills" / "mine" / "SKILL.md").read_text())
                    library.add(lib, src, replace=True)
                    self.assertIn("B", (lib / "skills" / "mine" / "SKILL.md").read_text())
            code, _, err = run_cli("library", "add", str(lib), str(Path(d) / "Mine"))
            self.assertEqual(code, 1)
            self.assertIn("--replace", err)


class PasteTarget(unittest.TestCase):
    def test_paste_in_tables_and_all(self):
        self.assertIn("paste", platforms.TARGET_ROWS)
        self.assertIn("paste", platforms.UNKNOWNS)
        with tempfile.TemporaryDirectory() as d:
            for tgt in ("paste", "all"):
                out = Path(d) / tgt
                self.assertEqual(run_cli("build", str(SAMPLE), "--targets", tgt, "--out", str(out))[0], 0, tgt)
                self.assertTrue((out / "paste" / "README.md").is_file())
                self.assertEqual(run_cli("report", str(SAMPLE), "--targets", tgt, "--out", str(out / "r"))[0], 0)
                self.assertIn("Target: paste", (out / "r" / "REPORT.md").read_text())
            lib = Path(d) / "lib"
            run_cli("library", "init", str(lib))
            run_cli("library", "add", str(lib), str(SAMPLE))
            for tgt in ("paste", "all"):
                code, so, _ = run_cli("library", "sync", str(lib), "--targets", tgt, "--out", str(Path(d) / "s" / tgt))
                self.assertEqual(code, 0, tgt)
                self.assertTrue(list((Path(d) / "s" / tgt).rglob("paste/README.md")))


class LibrarySafety(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.d = Path(self.t.name)
        self.lib = self.d / "lib"
        library.init(self.lib)

    def _skill(self, name="s1"):
        src = self.d / name
        src.mkdir()
        (src / "SKILL.md").write_text(f'---\nname: "{name}"\ndescription: "d"\n---\n\nbody\n')
        return src

    def test_symlink_refused(self):
        src = self._skill()
        (self.d / "secret.txt").write_text("secret")
        (src / "references").mkdir()
        os.symlink(self.d / "secret.txt", src / "references" / "leak.txt")
        with self.assertRaises(ValueError):
            library.add(self.lib, src)
        self.assertFalse((self.lib / "skills" / "s1").exists())
        link = self.d / "linkdir"
        os.symlink(src, link)
        with self.assertRaises(ValueError):
            library.add(self.lib, link)

    def test_nested_references_copied(self):
        src = self._skill("s2")
        (src / "references" / "sub" / "deep").mkdir(parents=True)
        (src / "references" / "top.txt").write_text("t")
        (src / "references" / "sub" / "deep" / "x.md").write_text("x")
        library.add(self.lib, src)
        self.assertEqual((self.lib / "skills" / "s2" / "references" / "sub" / "deep" / "x.md").read_text(), "x")
        out = self.d / "out"
        library.sync(self.lib, "claude", out)
        self.assertTrue(list(out.rglob("references/sub/deep/x.md")))

    def test_list_skips_symlinked_and_search_survives(self):
        library.add(self.lib, self._skill("good"))
        outside = self.d / "outside"
        outside.mkdir()
        (outside / "SKILL.md").write_text('---\nname: "evil"\ndescription: "d"\n---\nx\n')
        os.symlink(outside, self.lib / "skills" / "evil")
        bad = self.lib / "skills" / "bad"
        bad.mkdir()
        (bad / "SKILL.md").write_bytes(b"\xff\xfe not utf8")
        ids = [s["id"] for s in library.list_skills(self.lib)]
        self.assertEqual(ids, ["good"])
        self.assertEqual([s["id"] for s in library.search(self.lib, "body")], ["good"])
        with self.assertRaises(ValueError):
            library.read_skill(self.lib, "evil")

    def test_sync_keeps_users_business_md_and_instructions_verbatim(self):
        src = self._skill("s3")
        (src / "references").mkdir()
        (src / "references" / "business.md").write_text("MY OWN FILE")
        library.add(self.lib, src)
        out = self.d / "out"
        library.sync(self.lib, "all", out)
        mine = list(out.rglob("references/business.md"))
        self.assertTrue(mine)
        self.assertTrue(all(p.read_text() == "MY OWN FILE" for p in mine))
        self.assertTrue(list(out.rglob("business-context.md")))
        ins = (out / "s3" / "chatgpt-project" / "instructions.txt").read_text()
        self.assertEqual(ins.strip(), "body")
        self.assertNotIn("## Reference files", ins)
        self.assertTrue((out / "s3" / "chatgpt-project" / "README.md").is_file())


class Frontmatter(unittest.TestCase):
    def test_scalars(self):
        t = ('---\nname: \'it\'\'s\'\ndescription: >\n  Writes quotes\n  for clients.\n\n  Second.\nx: |\n  l1\n  l2\n---\nB\n')
        fm, body = library.parse_frontmatter(t)
        self.assertEqual(fm["name"], "it's")
        self.assertEqual(fm["description"], "Writes quotes for clients.\nSecond.\n")
        self.assertEqual(fm["x"], "l1\nl2\n")
        self.assertEqual(body, "B\n")
        self.assertEqual(library.parse_frontmatter('---\nname: "a \\"q\\""\ndescription: plain text: ok # c\n---\n')[0],
                         {"name": 'a "q"', "description": "plain text: ok"})
        self.assertEqual(library.parse_frontmatter("---\nd: >-\n  a\n  b\n---\n")[0]["d"], "a b")
        self.assertEqual(library.parse_frontmatter("---\r\nname: crlf\r\n---\r\nB")[0]["name"], "crlf")


class Scale(unittest.TestCase):
    def test_5000_conversations_under_15s(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import bench_history
        r = bench_history.bench(5000)
        self.assertLess(r["seconds"], 15, r)
        self.assertEqual(r["candidates"], 400)

    def test_index_matches_exhaustive_scan_on_small_input(self):
        import math
        import random
        from collections import Counter
        rnd = random.Random(3)
        vocab = ["alpha", "beta", "gamma", "delta", "omega", "sigma", "kappa", "theta", "lambda", "zeta"]
        docs = [[rnd.choice(vocab) for _ in range(rnd.randint(2, 6))] for _ in range(300)]

        def naive(docs, th=0.3):
            n = len(docs)
            df = Counter(t for d in docs for t in set(d))
            idf = {t: math.log((1 + n) / (1 + c)) + 1.0 for t, c in df.items()}
            vecs = [{t: (1 + math.log(c)) * idf[t] for t, c in Counter(d).items()} for d in docs]
            cents, members = [], []
            for i, v in enumerate(vecs):
                best, bi = 0.0, -1
                nv = math.sqrt(sum(x * x for x in v.values()))
                for ci, c in enumerate(cents):
                    nc = math.sqrt(sum(x * x for x in c.values()))
                    sc = sum(x * c.get(k, 0.0) for k, x in v.items()) / (nv * nc)
                    if sc > best:
                        best, bi = sc, ci
                if bi >= 0 and best >= th:
                    for k, x in v.items():
                        cents[bi][k] = cents[bi].get(k, 0.0) + x
                    members[bi].append(i)
                else:
                    cents.append(dict(v))
                    members.append([i])
            return members
        self.assertEqual(history.cluster(docs)[0], naive(docs))


class Misc(unittest.TestCase):
    def test_case_duplicate_knowledge_names(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "a").mkdir()
            (d / "b").mkdir()
            (d / "a" / "Guide.md").write_text("1")
            (d / "b" / "guide.md").write_text("2")
            a = model.blank("X", "do")
            a["knowledge_files"] = [{"path": "a/Guide.md"}, {"path": "b/guide.md"}]
            errs = model.validate(a, d)
            self.assertTrue(any("share the name" in e for e in errs), errs)

    def test_bom_assistant_json(self):
        with tempfile.TemporaryDirectory() as d:
            a = model.blank("Bom", "do it")
            (Path(d) / "assistant.json").write_bytes(b"\xef\xbb\xbf" + json.dumps(a).encode())
            self.assertEqual(model.load(d)[0]["name"], "Bom")

    def test_control_chars_escaped_in_yaml(self):
        a = model.blank("Na\x7fme", "x")
        a["description"] = "d\x85e f"
        md = skill.skill_md(a, []).decode()
        head = md.split("---")[1]
        for ch in ("\x7f", "\x85", " "):
            self.assertNotIn(ch, head)
        self.assertIn("\\u007f", head)

    def test_limits_sources(self):
        row = next(r for r in platforms.LIMITS if r["item"] == "GPT instructions")
        self.assertIsNone(row["source"])
        self.assertIn("unverified", row["note"])
        self.assertIn(platforms.OPENAI_FAQ, platforms.DATES["chatgpt-gpt"])
        from mover.targets import paste
        cop = next(x for x in paste.ASSISTANTS if x[0] == "microsoft-copilot")
        self.assertIsNone(cop[3])


if __name__ == "__main__":
    unittest.main()


class FinalVerifyFixes(unittest.TestCase):
    def test_nine_digit_numbers_only_redacted_after_ssn_label(self):
        from mover.importers.redact import redact
        for keep in ["Order 123456789 shipped.", "Budget " + "$" + "123456789 approved.", "Invoice 123456789 paid"]:
            self.assertEqual(redact(keep), keep)
        self.assertNotIn("123456789", redact("SSN: 123456789 on file"))
        self.assertNotIn("123456789", redact("social security number 123456789"))

    def test_report_title_escapes_control_chars(self):
        from mover.report import _safe
        out = _safe("Bad\x1b[31mName\x07")
        self.assertNotIn("\x1b", out)
        self.assertNotIn("\x07", out)
