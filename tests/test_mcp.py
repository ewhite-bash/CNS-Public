import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mover import brand, library  # noqa: E402


class Client:
    def __init__(self, lib):
        self.p = subprocess.Popen([sys.executable, "-m", "mover.mcp_server", "--library", str(lib)], cwd=ROOT,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.n = 0
        self.raw = []

    def send(self, method, params=None, notify=False):
        m = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            m["params"] = params
        if not notify:
            self.n += 1
            m["id"] = self.n
        self.p.stdin.write(json.dumps(m) + "\n")
        self.p.stdin.flush()
        if notify:
            return None
        line = self.p.stdout.readline()
        self.raw.append(line)
        return json.loads(line)

    def close(self):
        if self.p.stdin.closed:
            return
        self.p.stdin.close()
        rest = self.p.stdout.read()
        self.raw += rest.splitlines(True)
        self.p.wait(timeout=10)
        self.p.stderr.close()
        self.p.stdout.close()


class McpTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.lib = Path(self.t.name) / "lib"
        library.init(self.lib)
        library.add(self.lib, ROOT / "examples" / "sample-gpt" / "assistant.json")
        (self.lib / "context" / "business.md").write_text("# Acme Roofing\nTone: plain.\n")
        (Path(self.t.name) / "secret.txt").write_text("TOP SECRET")
        self.sid = library.list_skills(self.lib)[0]["id"]
        self.c = Client(self.lib)
        self.addCleanup(self.c.close)

    def test_full_session(self):
        c = self.c
        r = c.send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
        self.assertEqual(r["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(r["result"]["serverInfo"]["name"], brand.NAME)
        self.assertIn("tools", r["result"]["capabilities"])
        self.assertIn("prompts", r["result"]["capabilities"])
        c.send("notifications/initialized", notify=True)
        self.assertEqual(c.send("ping")["result"], {})
        tools = c.send("tools/list")["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, {"list_skills", "get_skill", "search_skills", "get_business_context"})
        for t in tools:
            self.assertEqual(t["annotations"], {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False})
            self.assertTrue(t["title"])

        def call(name, args=None):
            return c.send("tools/call", {"name": name, "arguments": args or {}})["result"]
        self.assertIn(self.sid, call("list_skills")["content"][0]["text"])
        self.assertIn("name:", call("get_skill", {"id": self.sid})["content"][0]["text"])
        self.assertIn(self.sid, call("search_skills", {"query": self.sid.split("-")[0]})["content"][0]["text"])
        self.assertIn("Acme Roofing", call("get_business_context")["content"][0]["text"])
        self.assertTrue(call("get_skill", {"id": "nope"})["isError"])
        pl = c.send("prompts/list")["result"]["prompts"]
        self.assertEqual(pl[0]["name"], self.sid)
        self.assertEqual(pl[0]["arguments"][0]["name"], "input")
        g = c.send("prompts/get", {"name": self.sid, "arguments": {"input": "HELLO-INPUT"}})["result"]
        txt = g["messages"][0]["content"]["text"]
        self.assertIn("HELLO-INPUT", txt)
        self.assertIn("## Business context", txt)
        self.assertNotIn("---\nname:", txt)

    def test_errors_and_version(self):
        c = self.c
        r = c.send("initialize", {"protocolVersion": "1999-01-01"})
        self.assertEqual(r["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(c.send("nope/method")["error"]["code"], -32601)
        self.assertEqual(c.send("tools/call", {"name": "get_skill", "arguments": {}})["error"]["code"], -32602)
        self.assertEqual(c.send("tools/call", {"name": "bogus"})["error"]["code"], -32602)
        self.assertEqual(c.send("prompts/get", {"name": "bogus"})["error"]["code"], -32602)
        self.assertEqual(c.send("tools/call", {"arguments": {}})["error"]["code"], -32602)

    def test_path_traversal_refused(self):
        for bad in ("../../secret.txt", "..", "../lib/skills/" + self.sid, "/etc/passwd", self.sid + "/../" + self.sid,
                    self.sid + "/references/x"):
            res = self.c.send("tools/call", {"name": "get_skill", "arguments": {"id": bad}})["result"]
            self.assertTrue(res.get("isError"), bad)
            self.assertNotIn("TOP SECRET", json.dumps(res))
            e = self.c.send("prompts/get", {"name": bad})
            self.assertIn("error", e, bad)

    def test_stdout_only_json(self):
        self.c.send("initialize", {})
        self.c.send("tools/list")
        self.c.p.stdin.write("not json\n")
        self.c.p.stdin.flush()
        self.assertEqual(json.loads(self.c.p.stdout.readline())["error"]["code"], -32700)
        self.c.close()
        for line in self.c.raw:
            if line.strip():
                self.assertEqual(json.loads(line)["jsonrpc"], "2.0")

    def test_bad_library(self):
        f = Path(self.t.name) / "a-file.txt"
        f.write_text("x", encoding="utf-8")
        r = subprocess.run([sys.executable, "-m", "mover.mcp_server", "--library", str(f)], cwd=ROOT,
                           capture_output=True, text=True, input="")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout, "")

    def test_new_folder_becomes_library(self):
        new = Path(self.t.name) / "brand-new"
        c = Client(new)
        try:
            r = c.send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
            self.assertIn("result", r)
            c.send("notifications/initialized", notify=True)
            r = c.send("tools/call", {"name": "list_skills", "arguments": {}})
            self.assertEqual(json.loads(r["result"]["content"][0]["text"]), [])
        finally:
            c.close()
        self.assertTrue((new / "library.json").is_file())

    def test_nonempty_folder_refused(self):
        lib = Path(self.t.name) / "documents"
        lib.mkdir()
        (lib / "taxes.pdf").write_text("mine", encoding="utf-8")
        r = subprocess.run([sys.executable, "-m", "mover.mcp_server", "--library", str(lib)], cwd=ROOT,
                           capture_output=True, text=True, input="")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout, "")
        self.assertIn("not empty", r.stderr)
        self.assertEqual(sorted(p.name for p in lib.iterdir()), ["taxes.pdf"])

    def test_empty_folder_with_space_becomes_library(self):
        lib = Path(self.t.name) / "My Skills"
        lib.mkdir()
        c = Client(lib)
        try:
            r = c.send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
            self.assertIn("result", r)
        finally:
            c.close()
        self.assertTrue((lib / "library.json").is_file())

    def test_tilde_path_expanded(self):
        import os
        home = Path(self.t.name) / "home"
        home.mkdir()
        env = dict(os.environ, HOME=str(home), USERPROFILE=str(home))
        p = subprocess.Popen([sys.executable, "-m", "mover.mcp_server", "--library", "~/skills"], cwd=ROOT, env=env,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        p.communicate("", timeout=30)
        self.assertEqual(p.returncode, 0)
        self.assertTrue((home / "skills" / "library.json").is_file())

    def test_unwritable_location_fails_cleanly(self):
        blocker = Path(self.t.name) / "blocker"
        blocker.write_text("x", encoding="utf-8")
        r = subprocess.run([sys.executable, "-m", "mover.mcp_server", "--library", str(blocker / "sub")], cwd=ROOT,
                           capture_output=True, text=True, input="")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout, "")
        self.assertIn("could not set up", r.stderr)

if __name__ == "__main__":
    unittest.main()
