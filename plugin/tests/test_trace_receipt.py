"""Tests for the trace writer and the receipt. Run from plugin/:  python3 -m unittest discover -s tests -v"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from router.decide import decide  # noqa: E402
from router.estimator import CHEAP_TOKENS_PER_STRONG_TOKEN as R  # noqa: E402
from router.estimator import CallProfile, Estimator  # noqa: E402
from router.policy import load_policy  # noqa: E402
from router.receipt import build_receipt, explain_latest, format_receipt  # noqa: E402
from router.trace import TraceWriter, Usage, read_trace  # noqa: E402
from router.types import EngineAdvice, SessionFeatures  # noqa: E402

POLICY = load_policy(str(Path(__file__).resolve().parents[2] / "policy" / "policy.yaml"))
EST = Estimator(POLICY)

REQUIRED_KEYS = {"schema", "task_id", "config", "decision_index", "ts_utc", "engine", "policy",
                 "decision", "estimate", "usage", "estimate_check", "outcome"}


def make_decision(current="strong", idle=5.0, call_index=5, quiet=0, advice_tier="strong"):
    f = SessionFeatures(call_index=call_index, prefix_tokens=60000, idle_seconds=idle,
                        failed_commands_in_window=0, same_file_edits=0, calls_since_last_switch=10,
                        quiet_calls=quiet, touched_paths=[], current_tier=current)
    p = CallProfile(60000, 0, 0, idle, current)
    a = EngineAdvice(tier=advice_tier, effort="low", confidence=0.9, reason="test")
    return f, p, a, decide(POLICY, EST, a, f, p, 0.0)


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "sub", "trace.jsonl")
        self.w = TraceWriter(self.path, EST, task_id="task-1", config="best")

    def tearDown(self):
        self.dir.cleanup()

    def write_call(self, usage, **kw):
        f, p, a, d = make_decision(**kw)
        self.w.begin_decision(f, "Fix the bug in payments/", "rules", a, d, p)
        self.w.complete_call(usage)

    def test_one_complete_record_per_decision(self):
        self.write_call(Usage("strong", 2000, 60000, 1000, 3.0))
        self.write_call(Usage("strong", 1000, 62000, 500, 2.0))
        self.w.finalize({"resolved": True})
        recs = read_trace(self.path)
        self.assertEqual(len(recs), 2)
        for r in recs:
            self.assertTrue(REQUIRED_KEYS <= set(r))
            self.assertEqual(r["outcome"], {"resolved": True})
            self.assertIn("features", r["engine"]["input"])
            self.assertIn("confidence", r["engine"]["output"])

    def test_records_the_rule_and_both_estimates(self):
        self.write_call(Usage("strong", 0, 60000, 0, 1.0), call_index=0)
        r = read_trace(self.path)[0]
        self.assertEqual(r["policy"]["rule"], "Start")
        self.assertIn("stay_usd", r["estimate"])
        self.assertIn("switch_usd", r["estimate"])

    def test_estimate_check_matches_hand_arithmetic(self):
        # Staying warm on strong with nothing new and no output: estimate 60000*0.03/1e6 = 0.0018.
        # The provider reports exactly that: reported cost 0.0018, ratio 1.
        self.write_call(Usage("strong", 0, 60000, 0, 1.0))
        c = read_trace(self.path)[0]["estimate_check"]
        self.assertAlmostEqual(c["estimated_usd"], 0.0018, places=7)
        self.assertAlmostEqual(c["reported_usd"], 0.0018, places=7)
        self.assertAlmostEqual(c["ratio"], 1.0, places=6)

    def test_estimate_check_exposes_a_drift(self):
        # The provider reports 10000 uncached tokens we did not expect: reported cost is higher.
        self.write_call(Usage("strong", 10000, 50000, 0, 1.0))
        c = read_trace(self.path)[0]["estimate_check"]
        self.assertGreater(c["ratio"], 1.0)

    def test_the_prompt_is_stored_as_a_digest_and_a_short_excerpt(self):
        self.write_call(Usage("strong", 0, 60000, 0, 1.0))
        inp = read_trace(self.path)[0]["engine"]["input"]
        self.assertEqual(len(inp["prompt_sha256"]), 64)
        self.assertLessEqual(len(inp["prompt_excerpt"]), 200)

    def test_a_decision_whose_call_never_finished_is_still_kept(self):
        f, p, a, d = make_decision()
        self.w.begin_decision(f, None, "rules", a, d, p)           # call fails; no complete_call
        f2, p2, a2, d2 = make_decision()
        self.w.begin_decision(f2, None, "rules", a2, d2, p2)       # next decision flushes the first
        self.w.complete_call(Usage("strong", 0, 60000, 0, 1.0))
        recs = read_trace(self.path)
        self.assertEqual(len(recs), 2)
        self.assertIsNone(recs[0]["usage"])

    def test_a_held_switch_is_logged_with_its_priced_alternative(self):
        # Warm cache, 6 calm calls, engine says cheap: N1 holds it. The record still shows both prices.
        self.write_call(Usage("strong", 0, 60000, 0, 1.0), quiet=6, advice_tier="cheap")
        r = read_trace(self.path)[0]
        self.assertEqual(r["policy"]["rule"], "N1")
        self.assertFalse(r["decision"]["switched"])
        self.assertGreater(r["estimate"]["switch_usd"], r["estimate"]["stay_usd"])


class ReceiptTests(unittest.TestCase):
    def records(self):
        dir_ = tempfile.TemporaryDirectory()
        self.addCleanup(dir_.cleanup)
        w = TraceWriter(os.path.join(dir_.name, "t.jsonl"), EST, "task-1", "best")
        for usage, kw in [
            (Usage("strong", 50000, 0, 500, 4.0), dict(call_index=0)),
            (Usage("strong", 1000, 50000, 300, 2.0), dict()),
            (Usage("cheap", 45000, 0, 100, 3.0), dict(current="strong", idle=10_000, quiet=6, advice_tier="cheap")),
        ]:
            f, p, a, d = make_decision(**kw)
            w.begin_decision(f, None, "rules", a, d, p)
            w.complete_call(usage)
        return read_trace(w.path)

    def test_figures_follow_from_the_records(self):
        rec = build_receipt(self.records(), EST)
        self.assertEqual(rec["calls"], 3)
        self.assertEqual(rec["switches"], 1)
        # strong calls: 0.01625 + 0.00255; cheap call: (45000*0.06 + 100*0.2)/1e6 = 0.00272
        self.assertAlmostEqual(rec["reference_cost_usd"], 0.01625 + 0.00255 + 0.00272, places=8)
        # cache hit rate: cached 50,000 of all input tokens (uncached 50,000 + 1,000 + 45,000 = 96,000)
        self.assertAlmostEqual(rec["cache_hit_rate"], 50000 / (50000 + 96000), places=8)
        self.assertEqual(rec["median_call_latency_seconds"], 3.0)
        self.assertEqual(rec["latency_target_seconds"], EST.policy.latency_target_seconds_per_call)   # rule L1
        self.assertEqual(rec["calls_over_latency_target"], 0)
        self.assertIn("target", format_receipt(rec))
        self.assertEqual(rec["actual_spend_usd"], 0.0)

    def test_the_pinned_estimate_is_labelled_and_can_beat_routing(self):
        rec = build_receipt(self.records(), EST)
        # Pinned: call 3 would re-read the warm 51,000-token prefix: min(51000, 45000/R) tokens cached.
        total3 = 45000 / R
        cached3 = min(51000, total3)
        call3 = ((total3 - cached3) * 0.30 + cached3 * 0.03 + 100 * 2.5) / 1e6
        self.assertAlmostEqual(rec["estimated_pinned_cost_usd"], 0.01625 + 0.00255 + call3, places=6)
        text = format_receipt(rec)
        self.assertIn("ESTIMATE", text)
        self.assertIn("Actual spend: $0.00", text)

    def test_a_switch_that_cost_more_than_staying_shows_as_extra_cost(self):
        rec = build_receipt(self.records(), EST)
        self.assertLess(rec["estimated_saving_usd"], 0)
        self.assertIn("extra cost", format_receipt(rec))

    def test_route_explains_the_latest_decisions_in_plain_words(self):
        text = explain_latest(self.records(), how_many=2)
        self.assertEqual(len(text.splitlines()), 2)
        self.assertIn("rule", text)
        self.assertIn("switched to", text)

    def test_route_with_no_decisions_says_so(self):
        self.assertIn("not made a decision", explain_latest([]))


if __name__ == "__main__":
    unittest.main()
