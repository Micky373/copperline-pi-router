"""Tests for tools/estimate_vs_reported.py: it must pick the estimate for the tier that answered."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import estimate_vs_reported as ev  # noqa: E402


def rec(i, switched, stay, switch, reported, warm=True, level=None):
    r = {"decision_index": i, "decision": {"switched": switched},
         "estimate": {"stay_usd": stay, "switch_usd": switch, "cache_warm": warm},
         "usage": {"reference_cost_usd": reported, "tier": "strong"}}
    if level:
        r["level"] = level
    return r


class EstimateVsReported(unittest.TestCase):
    def rows(self, records):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.jsonl"
            p.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
            return ev.load([str(p)])

    def test_a_switched_call_is_compared_with_the_switch_estimate_a_stayed_call_with_the_stay_estimate(self):
        rows = self.rows([rec(0, False, 0.01, 0.05, 0.012), rec(1, True, 0.01, 0.05, 0.04)])
        self.assertEqual([r["estimated"] for r in rows], [0.01, 0.05])
        self.assertAlmostEqual(rows[0]["ratio"], 1.2)
        self.assertAlmostEqual(rows[1]["ratio"], 0.8)

    def test_subtask_records_and_calls_without_usage_are_skipped(self):
        bad = rec(2, False, 0.01, 0.01, 0.01)
        bad["usage"] = None
        rows = self.rows([rec(0, False, 0.01, 0.01, 0.01, level="subtask"), bad])
        self.assertEqual(rows, [])

    def test_the_report_states_totals_computed_from_the_rows(self):
        text = ev.render(self.rows([rec(0, False, 0.01, 0.01, 0.02), rec(1, False, 0.03, 0.03, 0.02)]), ["t.jsonl"])
        self.assertIn("estimated $0.0400, reported $0.0400 (ratio 1.00)", text)


if __name__ == "__main__":
    unittest.main()
