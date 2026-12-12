"""Tests for the cost estimator, with the arithmetic worked out by hand.

Prices (shipped policy, USD per 1M tokens):
    strong: input 0.30, cached 0.03, output 2.50, write premium 1.0
    cheap:  input 0.06, cached 0.03, output 0.20, write premium 1.0
Run from the plugin/ folder:  python3 -m unittest discover -s tests -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from router.estimator import CHEAP_TOKENS_PER_STRONG_TOKEN as R  # noqa: E402
from router.estimator import CallProfile, Estimator, convert_tokens  # noqa: E402
from router.policy import load_policy  # noqa: E402

POLICY_FILE = Path(__file__).resolve().parents[2] / "policy" / "policy.yaml"


def profile(**overrides):
    base = dict(prefix_tokens=60000, new_tokens=0, expected_output_tokens=0,
                idle_seconds=5.0, current_tier="strong", cache_reset=False)
    base.update(overrides)
    return CallProfile(**base)


class EstimatorTests(unittest.TestCase):
    def setUp(self):
        self.est = Estimator(load_policy(str(POLICY_FILE)))

    def test_warm_session_makes_the_switch_dearer_than_staying(self):
        # stay (warm, strong): 60000 * 0.03 / 1e6 = 0.0018
        # switch (cold, cheap): 60000 * R * 0.06 / 1e6 = 0.003257
        e = self.est.estimate(profile(), "cheap")
        self.assertTrue(e.cache_warm)
        self.assertAlmostEqual(e.stay_usd, 0.0018, places=7)
        self.assertAlmostEqual(e.switch_usd, 60000 * R * 0.06 / 1e6, places=7)
        self.assertGreater(e.switch_usd, e.stay_usd)

    def test_cold_cache_makes_the_switch_cheaper_than_staying(self):
        # idle past the cache lifetime: stay is cold too: 60000 * 0.30 / 1e6 = 0.018
        e = self.est.estimate(profile(idle_seconds=10_000), "cheap")
        self.assertFalse(e.cache_warm)
        self.assertAlmostEqual(e.stay_usd, 0.018, places=7)
        self.assertLess(e.switch_usd, e.stay_usd)

    def test_a_compaction_is_a_cache_reset(self):
        e = self.est.estimate(profile(idle_seconds=1.0, cache_reset=True), "cheap")
        self.assertFalse(e.cache_warm)
        self.assertAlmostEqual(e.stay_usd, 0.018, places=7)

    def test_switch_to_the_same_tier_costs_exactly_the_same_as_staying(self):
        e = self.est.estimate(profile(), "strong")
        self.assertEqual(e.stay_usd, e.switch_usd)

    def test_new_and_output_tokens_are_priced(self):
        # warm stay on strong: (60000*0.03 + 2000*0.30 + 1000*2.50) / 1e6 = 0.0049
        e = self.est.estimate(profile(new_tokens=2000, expected_output_tokens=1000), "strong")
        self.assertAlmostEqual(e.stay_usd, 0.0049, places=7)

    def test_the_prefix_is_converted_between_tokenizers(self):
        self.assertAlmostEqual(convert_tokens(52316, "strong", "cheap"), 47337, places=3)
        self.assertAlmostEqual(convert_tokens(47337, "cheap", "strong"), 52316, places=3)
        self.assertEqual(convert_tokens(100, "strong", "strong"), 100)

    def test_payback_is_zero_when_the_switch_is_not_dearer_even_now(self):
        self.assertEqual(self.est.payback_calls(profile(idle_seconds=10_000), "cheap"), 0.0)

    def test_payback_with_numbers_for_a_warm_downswitch(self):
        # Output-heavy calls: 1000 output tokens per call, 2000 new tokens per call.
        p = profile(new_tokens=2000, expected_output_tokens=1000)
        warm_stay = (60000 * 0.03 + 2000 * 0.30 + 1000 * 2.50) / 1e6
        cold_switch = ((60000 + 2000) * R * 0.06 + 1000 * 0.20) / 1e6
        warm_switch = (60000 * R * 0.03 + 2000 * R * 0.06 + 1000 * 0.20) / 1e6
        self.assertLess(cold_switch, warm_stay)       # cheaper even on the first call
        self.assertEqual(self.est.payback_calls(p, "cheap"), 0.0)
        self.assertLess(warm_switch, warm_stay)

    def test_an_upswitch_on_a_warm_session_never_pays_per_call(self):
        # cheap is cheaper per call than strong, so switching UP only pays by quality, not by price.
        p = profile(current_tier="cheap", prefix_tokens=50000, new_tokens=1000, expected_output_tokens=500)
        self.assertIsNone(self.est.payback_calls(p, "strong"))

    def test_reported_cost_matches_hand_arithmetic(self):
        # strong: 10000 uncached, 40000 cached, 500 output:
        # (10000*0.30 + 40000*0.03 + 500*2.50) / 1e6 = 0.00545
        c = self.est.reported_cost("strong", uncached_input_tokens=10000,
                                   cached_input_tokens=40000, output_tokens=500)
        self.assertAlmostEqual(c, 0.00545, places=8)

    def test_the_estimate_for_staying_agrees_with_the_reported_cost_of_the_same_call(self):
        # If the provider reports exactly what we predicted, the two costs match.
        p = profile(new_tokens=2000, expected_output_tokens=1000)
        predicted = self.est.estimate(p, "strong").stay_usd
        reported = self.est.reported_cost("strong", uncached_input_tokens=2000,
                                          cached_input_tokens=60000, output_tokens=1000)
        self.assertAlmostEqual(predicted, reported, places=9)


if __name__ == "__main__":
    unittest.main()
