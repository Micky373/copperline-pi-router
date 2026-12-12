"""Tests for tools/explain_decision.py, using the real first plugin run's trace (evidence/first_plugin_run/trace.jsonl).

Facts read from that trace: decision 6 switched strong -> cheap by rule D1 (stay $0.00070 vs switch $0.00036, the cheap call
reported $0.00032); decision 16 switched cheap -> strong by rule E1 (stay $0.00046 vs switch $0.00509).
Run from plugin/:  python3 -m unittest discover -s tests -v
"""
import sys
import unittest
from argparse import Namespace
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

import explain_decision as ed   # noqa: E402

TRACE = REPO / "evidence" / "first_plugin_run" / "trace.jsonl"


@unittest.skipUnless(TRACE.exists(), "first plugin run trace not present")
class ExplainTests(unittest.TestCase):
    def setUp(self):
        self.records = ed.load(TRACE)

    def test_a_switch_is_explained_with_the_model_that_ran_and_both_prices(self):
        text = ed.explain(self.records[6])
        self.assertIn("switched from the strong model to the cheap model", text)
        self.assertIn("nvidia/nemotron-3.5-lightning-30b-a3b", text)
        self.assertIn("rule D1", text)
        self.assertIn("staying on the strong model would have cost $0.00070", text)
        self.assertIn("moving to the cheap model would have cost $0.00036", text)
        self.assertIn("reported $0.00032", text)

    def test_a_step_up_shows_why_the_estimate_was_high(self):
        text = ed.explain(self.records[16])
        self.assertIn("rule E1", text)
        self.assertIn("staying on the cheap model would have cost $0.00046", text)
        self.assertIn("$0.00509", text)

    def test_sample_picks_the_first_and_last_and_spreads_the_rest(self):
        picked = ed.pick(self.records, Namespace(index=None, switches=False, sample=5))
        self.assertEqual(len(picked), 5)
        self.assertEqual(picked[0]["decision_index"], 0)
        self.assertEqual(picked[-1]["decision_index"], len(self.records) - 1)

    def test_switch_filter(self):
        picked = ed.pick(self.records, Namespace(index=None, switches=True, sample=5))
        self.assertEqual([r["decision_index"] for r in picked], [6, 16])

    def test_a_subtask_record_is_explained_without_engine_fields(self):
        rec = {"decision_index": 3, "level": "subtask",
               "policy": {"rule": "S1", "note": "starts cheap"},
               "decision": {"model": "nvidia/x", "refused": False},
               "subtask": {"spec_tokens": 120},
               "usage": {"reference_cost_usd": 0.0001, "uncached_input_tokens": 500,
                         "cached_input_tokens": 0, "output_tokens": 50}}
        text = ed.explain(rec)
        self.assertIn("sub-task ran on nvidia/x", text)
        self.assertIn("fresh context", text)


if __name__ == "__main__":
    unittest.main()
