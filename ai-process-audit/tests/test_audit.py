import json, subprocess, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cns_ai_process_audit import questions, scoring, report, mcp_server  # noqa: E402


class Parity(unittest.TestCase):
    # Hand-computed from the mini assessment JS (opsRange/growthRange/dollarsFor).
    def test_ops_two_workflows(self):
        a = {"path": "ops", "o_workflow": ["intake", "billing"], "o_hours": "10to20", "o_cost": "50to100"}
        # n=2: lo=round(10*0.3)=3, hi=round(20*0.5)=10 -> mid 6.5, 6.5*52*75
        e = scoring.estimate(a)
        self.assertEqual((e["hours_per_week_low"], e["hours_per_week_high"]), (3, 10))
        self.assertEqual(e["dollars_per_year_mid"], round(6.5 * 52 * 75))
        self.assertFalse(e["hourly_cost_assumed"])

    def test_js_parity_cases(self):
        # Same answers as tests/fixtures/js_parity.json, which records the live mini assessment's own output.
        cases = [
            ({"path": "ops", "o_workflow": ["intake", "billing"], "o_hours": "10to20", "o_cost": "50to100"}, (3, 10, 6.5, 25350)),
            ({"path": "ops", "o_workflow": ["billing"], "o_hours": "under5"}, (1, 1, 1.0, 2080)),
            ({"path": "ops", "o_workflow": ["intake"], "o_hours": "5to10"}, (1, 3, 2.0, 4160)),
            ({"path": "growth", "g_stall": ["leads", "followup", "quotes"], "g_inquiries": ["hi-repeat", "low-complex"], "g_volume": "high"}, (6, 9, 7.5, 15600)),
            ({"path": "both", "g_inquiries": ["mod-repeat"], "g_volume": "low", "o_workflow": ["intake"], "o_hours": "5to10", "o_cost": "100plus"}, (3, 6, 4.5, 29250)),
            ({"path": "both", "g_stall": ["leads", "followup"], "g_inquiries": ["hi-repeat"], "g_volume": "very-high", "o_workflow": ["intake", "billing", "support"], "o_hours": "20plus"}, (15, 32, 23.5, 48880)),
        ]
        for a, exp in cases:
            e = scoring.estimate(a)
            self.assertEqual((e["hours_per_week_low"], e["hours_per_week_high"], e["hours_per_week_mid"], e["dollars_per_year_mid"]), exp)

    def test_parity_with_recorded_node_run(self):
        # tests/fixtures/js_parity.json holds the live mini assessment's own output for these answers (node run).
        fx = json.loads((ROOT / "tests" / "fixtures" / "js_parity.json").read_text())
        self.assertGreaterEqual(len(fx["cases"]), 6)
        for c in fx["cases"]:
            e = scoring.estimate(c["answers"])
            self.assertEqual([e["hours_per_week_low"], e["hours_per_week_high"]], c["hours"], c["answers"])
            self.assertEqual((e["hours_per_week_mid"], e["hourly_cost_used"], e["hourly_cost_assumed"], e["dollars_per_year_mid"]),
                             (c["mid"], c["rate"], c["assumed"], c["dollars"]), c["answers"])

    def test_ops_one_workflow_default_rate(self):
        a = {"path": "ops", "o_workflow": ["billing"], "o_hours": "under5"}
        e = scoring.estimate(a)
        self.assertEqual((e["hours_per_week_low"], e["hours_per_week_high"]), (1, 1))  # round(2*.15)=0->1, round(5*.25)=1
        self.assertTrue(e["hourly_cost_assumed"])
        self.assertEqual(e["dollars_per_year_mid"], 1 * 52 * 40)

    def test_growth_points(self):
        a = {"path": "growth", "g_stall": ["leads", "followup", "quotes"], "g_inquiries": ["hi-repeat", "low-complex"], "g_volume": "high"}
        # pts = 2 (max of picks) + 2 + extra min(3,2)=2 -> index 6 -> (6,9)
        self.assertEqual(scoring.growth_range(a), (6, 9))

    def test_growth_minimal_is_zero(self):
        self.assertEqual(scoring.growth_range({"path": "growth", "g_inquiries": ["minimal"]}), (0, 0))

    def test_both_adds(self):
        a = {"path": "both", "g_inquiries": ["mod-repeat"], "g_volume": "low", "o_workflow": ["intake"], "o_hours": "5to10"}
        self.assertEqual(scoring.ops_range(a), (1, 3))  # JS Math.round(2.5) = 3
        self.assertEqual(scoring.hours_range(a), (3, 6))  # plus growth index 1 = (2, 3)

    def test_growth_and_ops_picks_make_both(self):
        self.assertEqual(questions.path_of({"path": ["growth", "ops"]}), "both")


class Flow(unittest.TestCase):
    def test_start(self):
        self.assertEqual(questions.flow_for({}), ["path"])
        self.assertEqual(questions.next_questions({})[0]["id"], "path")

    def test_regulated_adds_reg_with_legend(self):
        a = {"path": "ops", "industry": ["healthcare"]}
        self.assertIn("reg", questions.flow_for(a))
        self.assertIn("PHI", questions.question_for("reg", a)["text"])

    def test_prune_drops_other_branch(self):
        a = {"path": "growth", "o_hours": "5to10", "g_volume": "low"}
        self.assertEqual(questions.prune(a), {"path": "growth", "g_volume": "low"})

    def test_validate(self):
        self.assertTrue(questions.validate({"nope": 1}))
        self.assertTrue(questions.validate({"path": ["zzz"]}))
        self.assertTrue(questions.validate({"size": ["1-10", "11-50"]}))
        self.assertEqual(questions.validate({"path": "ops"}), [])
        self.assertTrue(questions.validate([]))


class Report(unittest.TestCase):
    A = {"path": "ops", "industry": ["finance"], "o_workflow": ["billing", "reporting"], "o_hours": "10to20",
         "o_cost": "25to50", "review": ["each"], "reg": "yes", "systems": ["scattered"]}

    def test_report_sections(self):
        r = report.markdown(self.A)
        for s in ("Hours and dollars", "Three places AI can help", "Your first workflow", "Data check", "mini-assessment"):
            self.assertIn(s, r)
        self.assertIn("Regulated data is involved", r)
        self.assertNotIn("\u2014", r)  # no em dash

    def test_partial_says_missing(self):
        self.assertIn("still unanswered", report.markdown({"path": "ops"}))

    def test_no_pricing_leak(self):
        r = report.markdown(self.A).lower()
        for bad in ("$" + "999", "retainer", "margin"):
            self.assertNotIn(bad, r)


class Mcp(unittest.TestCase):
    def rpc(self, *msgs):
        p = subprocess.run([sys.executable, "-m", "cns_ai_process_audit.mcp_server"], input="\n".join(json.dumps(m) for m in msgs) + "\n",
                           capture_output=True, text=True, cwd=ROOT, timeout=30)
        return [json.loads(l) for l in p.stdout.splitlines()], p.stderr

    def test_session(self):
        out, err = self.rpc(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_audit_questions", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "score_audit", "arguments": {"answers": Report.A}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "score_audit", "arguments": {"answers": {"path": "bad"}}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 7, "method": "bogus"})
        self.assertEqual(len(out), 7)  # the notification gets no reply
        self.assertEqual(out[0]["result"]["serverInfo"]["name"], "cloudnsite-ai-process-audit")
        tools = out[1]["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, {"get_audit_questions", "score_audit", "get_audit_report"})
        self.assertTrue(all(t["annotations"]["readOnlyHint"] and not t["annotations"]["destructiveHint"] for t in tools))
        self.assertEqual(json.loads(out[2]["result"]["content"][0]["text"])["questions"][0]["id"], "path")
        self.assertIn("estimate", json.loads(out[3]["result"]["content"][0]["text"]))
        self.assertTrue(out[4]["result"]["isError"])
        self.assertEqual(out[5]["error"]["code"], -32602)
        self.assertEqual(out[6]["error"]["code"], -32601)

    def test_bad_json_and_stdout_clean(self):
        out, _ = self.rpc({"jsonrpc": "2.0", "id": 1, "method": "ping"})
        self.assertEqual(out[0]["result"], {})
        p = subprocess.run([sys.executable, "-m", "cns_ai_process_audit.mcp_server"], input="not json\n", capture_output=True, text=True, cwd=ROOT, timeout=30)
        self.assertEqual(json.loads(p.stdout)["error"]["code"], -32700)

    def test_no_network_or_write_imports(self):
        src = "".join((ROOT / "cns_ai_process_audit" / f).read_text() for f in ("mcp_server.py", "scoring.py", "questions.py", "report.py"))
        for bad in ("import socket", "import urllib", "import requests", "http.client", "import subprocess", "open(", "import os"):
            self.assertNotIn(bad, src)


if __name__ == "__main__":
    unittest.main()
