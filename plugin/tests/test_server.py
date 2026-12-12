"""End-to-end tests of the Python half: messages in, routing decisions and trace out.

Run from plugin/:  python3 -m unittest discover -s tests -v
"""
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from router.server import RouterServer, serve  # noqa: E402
from router.trace import read_trace  # noqa: E402

POLICY_FILE = str(Path(__file__).resolve().parents[2] / "policy" / "policy.yaml")


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.trace_path = os.path.join(self.dir.name, "trace.jsonl")
        self.s = RouterServer()
        self.t = 1000.0
        r = self.s.handle({"op": "init", "policy_path": POLICY_FILE, "trace_path": self.trace_path,
                           "task_id": "t1", "config": "best", "engine": "rules"})
        self.assertTrue(r["ok"], r)

    def tearDown(self):
        self.dir.cleanup()

    def route(self, recent=None, paths=None, prompt="fix it"):
        self.t += 3
        return self.s.handle({"op": "route", "reason": "continuation", "prompt": prompt,
                              "recent": recent or [], "paths": paths or [], "now": self.t})

    def usage(self, tier="strong", uncached=1000, cached=50000, out=300):
        self.t += 3
        return self.s.handle({"op": "usage", "tier": tier, "uncached_input": uncached,
                              "cached_input": cached, "output": out, "latency": 3.0, "now": self.t})

    def test_first_call_starts_on_the_strong_model(self):
        r = self.route()
        self.assertEqual((r["tier"], r["rule"]), ("strong", "Start"))
        self.assertEqual(r["pi_provider"], "google")
        self.assertEqual(r["model"], "gemini-3.5-flash-lite")

    def test_two_failed_commands_are_counted_and_hold_the_strong_model(self):
        self.route(); self.usage()
        self.route(recent=[{"tool": "bash", "is_error": True}]); self.usage()
        r = self.route(recent=[{"tool": "bash", "is_error": True}])
        self.assertEqual((r["tier"], r["rule"]), ("strong", "U1"))

    def test_repeated_edits_to_one_file_trigger_u2(self):
        self.route(); self.usage()
        for _ in range(2):
            self.route(recent=[{"tool": "edit", "is_error": False, "path": "src/a.py"}]); self.usage()
        r = self.route(recent=[{"tool": "edit", "is_error": False, "path": "src/a.py"}])
        self.assertEqual(r["rule"], "U2")

    def test_a_payments_path_keeps_the_strong_model_after_a_long_calm_stretch(self):
        self.route(); self.usage()
        r = None
        for _ in range(12):
            r = self.route(paths=["payments/ledger.py"]); self.usage()
        self.assertEqual(r["tier"], "strong")

    def test_a_calm_session_steps_down_once_the_cache_is_cold(self):
        self.route(); self.usage()
        for _ in range(7):
            self.route(); self.usage()
        self.t += 10_000                                  # a long idle gap: the cache has expired
        r = self.route()
        self.assertEqual(r["tier"], "cheap")
        self.assertTrue(r["switched"])

    def test_a_compaction_makes_the_next_decision_price_a_cold_cache(self):
        self.route(); self.usage()
        self.s.handle({"op": "compaction"})
        self.route()
        last = read_trace(self.trace_path)[-1] if read_trace(self.trace_path) else None
        self.usage()
        rec = read_trace(self.trace_path)[-1]
        self.assertFalse(rec["estimate"]["cache_warm"])

    def test_usage_is_written_next_to_its_decision_and_finalize_returns_a_receipt(self):
        self.route(); self.usage()
        self.route(); self.usage()
        out = self.s.handle({"op": "finalize", "outcome": {"resolved": False}})
        recs = read_trace(self.trace_path)
        self.assertEqual(len(recs), 2)
        self.assertTrue(all(r["outcome"] == {"resolved": False} for r in recs))
        self.assertIn("Routing receipt", out["receipt"])
        self.assertEqual(out["data"]["calls"], 2)

    def test_explain_answers_in_plain_words(self):
        self.route(); self.usage()
        text = self.s.handle({"op": "explain", "n": 1})["text"]
        self.assertIn("Call 1", text)

    def test_errors_come_back_as_error_replies_not_crashes(self):
        self.assertIn("error", RouterServer().handle({"op": "route", "now": 1}))
        self.assertIn("error", self.s.handle({"op": "nonsense"}))

    def test_unknown_engine_is_rejected(self):
        r = RouterServer().handle({"op": "init", "policy_path": POLICY_FILE, "trace_path": self.trace_path,
                                   "task_id": "t", "config": "c", "engine": "magic"})
        self.assertIn("error", r)

    def test_the_json_lines_loop_answers_each_line(self):
        lines = [json.dumps({"op": "init", "policy_path": POLICY_FILE, "trace_path": self.trace_path,
                             "task_id": "t", "config": "c"}),
                 json.dumps({"op": "route", "now": 5.0}), "not json"]
        out = io.StringIO()
        serve(io.StringIO("\n".join(lines) + "\n"), out)
        replies = [json.loads(x) for x in out.getvalue().splitlines()]
        self.assertTrue(replies[0]["ok"])
        self.assertEqual(replies[1]["rule"], "Start")
        self.assertIn("error", replies[2])


if __name__ == "__main__":
    unittest.main()
