"""Tests for the sub-task routing level: the planner, then the server ops, trace and receipt.

Policy used (policy/policy.yaml): subtask.default_tier cheap, max_spec_tokens 2000, floor F1 on payments/ and auth/.
A spec of N characters counts as ceil(N/4) tokens, so 8000 characters is 2000 tokens (allowed) and 8004 is 2001 (refused).
Run from plugin/:  python3 -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from router.policy import load_policy                      # noqa: E402
from router.server import RouterServer                     # noqa: E402
from router.subtask import estimate_spec_tokens, paths_named_in, plan_subtask   # noqa: E402
from router.trace import read_trace                        # noqa: E402

POLICY_FILE = str(Path(__file__).resolve().parents[2] / "policy" / "policy.yaml")
POLICY = load_policy(POLICY_FILE)


class PlannerTests(unittest.TestCase):
    def test_a_plain_spec_goes_to_the_default_tier(self):
        plan = plan_subtask(POLICY, "Add a docstring to utils/strings.py::slugify.")
        self.assertTrue(plan.allowed)
        self.assertEqual((plan.tier, plan.rule, plan.effort), ("cheap", "S1", "low"))

    def test_a_floor_path_in_the_spec_raises_the_tier(self):
        plan = plan_subtask(POLICY, "Refactor payments/charge.py so retries are idempotent.")
        self.assertEqual((plan.tier, plan.rule), ("strong", "F1"))
        self.assertEqual(plan.floor_paths, ["payments/charge.py"])

    def test_a_floor_path_given_explicitly_also_counts(self):
        plan = plan_subtask(POLICY, "Tidy the imports.", ["auth/session.py"])
        self.assertEqual((plan.tier, plan.rule), ("strong", "F1"))

    def test_spec_size_limit_is_exact(self):
        self.assertEqual(estimate_spec_tokens("x" * 8000), 2000)
        self.assertTrue(plan_subtask(POLICY, "x" * 8000).allowed)
        refused = plan_subtask(POLICY, "x" * 8004)
        self.assertFalse(refused.allowed)
        self.assertEqual(refused.rule, "S2")

    def test_paths_are_found_in_prose(self):
        self.assertEqual(paths_named_in("see src/a/b.py and docs/x.md.", ["z/y.py"]),
                         ["src/a/b.py", "docs/x.md.", "z/y.py"])


class ServerSubtaskTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.trace_path = os.path.join(self.dir.name, "trace.jsonl")
        self.s = RouterServer()
        self.s.handle({"op": "init", "policy_path": POLICY_FILE, "trace_path": self.trace_path,
                       "task_id": "t", "config": "best", "engine": "rules"})

    def tearDown(self):
        self.dir.cleanup()

    def test_plan_then_usage_writes_one_subtask_record_with_cost(self):
        plan = self.s.handle({"op": "subtask_plan", "spec": "Write a test for slugify.", "paths": []})
        self.assertEqual((plan["allowed"], plan["tier"], plan["model"]),
                         (True, "cheap", "nvidia/nemotron-3.5-lightning-30b-a3b"))
        self.assertEqual(plan["pi_provider"], "nvidia")
        reply = self.s.handle({"op": "subtask_usage", "tier": "cheap", "uncached_input": 1000,
                               "cached_input": 0, "output": 500, "latency": 4.0})
        self.assertAlmostEqual(reply["reference_cost_usd"], 1000 * 0.06 / 1e6 + 500 * 0.20 / 1e6, places=10)
        (rec,) = read_trace(self.trace_path)
        self.assertEqual(rec["level"], "subtask")
        self.assertTrue(rec["subtask"]["fresh_context"])
        self.assertFalse(rec["decision"]["switched"])
        self.assertEqual(rec["usage"]["tier"], "cheap")

    def test_a_refused_spec_is_logged_without_usage(self):
        plan = self.s.handle({"op": "subtask_plan", "spec": "x" * 9000, "paths": []})
        self.assertFalse(plan["allowed"])
        (rec,) = read_trace(self.trace_path)
        self.assertTrue(rec["decision"]["refused"])
        self.assertIsNone(rec["usage"])

    def test_subtask_cost_is_in_the_receipt_but_not_in_the_main_call_count(self):
        self.s.handle({"op": "route", "reason": "continuation", "prompt": "go", "recent": [], "paths": [], "now": 1.0})
        self.s.handle({"op": "usage", "tier": "strong", "uncached_input": 1000, "cached_input": 0,
                       "output": 100, "latency": 1.0, "now": 2.0})
        self.s.handle({"op": "subtask_plan", "spec": "Write a test.", "paths": []})
        self.s.handle({"op": "subtask_usage", "tier": "cheap", "uncached_input": 1000, "cached_input": 0,
                       "output": 500, "latency": 4.0})
        out = self.s.handle({"op": "finalize", "outcome": {"resolved": None}})
        data = out["data"]
        self.assertEqual(data["calls"], 1)
        self.assertEqual(data["subtasks"]["count"], 1)
        main = 1000 * 0.30 / 1e6 + 100 * 2.50 / 1e6
        sub = 1000 * 0.06 / 1e6 + 500 * 0.20 / 1e6
        self.assertAlmostEqual(data["reference_cost_usd"], main + sub, places=9)
        self.assertIn("Sub-tasks: 1", out["receipt"])

    def test_subtask_does_not_change_the_main_session_tier(self):
        self.s.handle({"op": "route", "reason": "continuation", "prompt": "go", "recent": [], "paths": [], "now": 1.0})
        self.s.handle({"op": "usage", "tier": "strong", "uncached_input": 1000, "cached_input": 0,
                       "output": 100, "latency": 1.0, "now": 2.0})
        self.s.handle({"op": "subtask_plan", "spec": "Write a test.", "paths": []})
        self.s.handle({"op": "subtask_usage", "tier": "cheap", "uncached_input": 10, "cached_input": 0,
                       "output": 5, "latency": 1.0})
        self.assertEqual(self.s.session.current_tier, "strong")


if __name__ == "__main__":
    unittest.main()
