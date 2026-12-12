"""Tests for the policy loader. Run from the plugin/ folder:  python3 -m unittest -v

The tests that matter most: a missing floor is an error (not a default), and an engine's
answer can never end up below a floor.
"""
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import yaml  # noqa: E402

from router.policy import PolicyError, load_policy, parse_policy  # noqa: E402

POLICY_FILE = Path(__file__).resolve().parents[2] / "policy" / "policy.yaml"


def shipped_doc():
    with open(POLICY_FILE, "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


class ShippedPolicy(unittest.TestCase):
    def test_shipped_policy_loads(self):
        policy = load_policy(str(POLICY_FILE))
        self.assertEqual(policy.version, "1.0.0")
        self.assertEqual(policy.models["strong"].id, "gemini-3.5-flash-lite")

    def test_price_gap_is_at_least_3x_on_both_sides(self):
        gap_in, gap_out = load_policy(str(POLICY_FILE)).price_gap()
        self.assertGreaterEqual(gap_in, 3.0)
        self.assertGreaterEqual(gap_out, 3.0)

    def test_file_that_does_not_exist_is_an_error(self):
        with self.assertRaises(PolicyError):
            load_policy("/no/such/policy.yaml")


class FailsClosed(unittest.TestCase):
    def assert_rejected(self, mutate):
        doc = copy.deepcopy(shipped_doc())
        mutate(doc)
        with self.assertRaises(PolicyError):
            parse_policy(doc)

    def test_missing_floors_is_an_error_not_no_floor(self):
        self.assert_rejected(lambda d: d.pop("floors"))

    def test_empty_floors_is_an_error(self):
        self.assert_rejected(lambda d: d.update(floors=[]))

    def test_floor_without_min_tier_is_an_error(self):
        self.assert_rejected(lambda d: d["floors"][0].pop("min_tier"))

    def test_floor_with_unknown_tier_is_an_error(self):
        self.assert_rejected(lambda d: d["floors"][0].update(min_tier="premium"))

    def test_floor_with_old_field_name_is_an_error(self):
        # The scenario in PREDICTIONS.md: a schema rename must not silently drop the floor.
        def rename(d):
            d["floors"][0]["minimum_tier"] = d["floors"][0].pop("min_tier")
        self.assert_rejected(rename)

    def test_model_outside_the_two_tiers_is_rejected(self):
        self.assert_rejected(lambda d: d["models"].update(extra={"id": "x"}))

    def test_missing_price_is_an_error(self):
        self.assert_rejected(lambda d: d["models"]["cheap"].pop("output"))

    def test_negative_price_is_an_error(self):
        self.assert_rejected(lambda d: d["models"]["cheap"].update(input=-1))

    def test_price_gap_under_3x_is_rejected(self):
        self.assert_rejected(lambda d: d["models"]["cheap"].update(input=0.2))

    def test_missing_required_rule_is_an_error(self):
        self.assert_rejected(lambda d: d.update(step_up=[r for r in d["step_up"] if r["id"] != "U2"]))

    def test_bad_confidence_is_an_error(self):
        self.assert_rejected(lambda d: d["engine"].update(min_confidence=1.5))

    def test_invalid_yaml_is_an_error(self):
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as tmp:
            tmp.write("floors: [unclosed")
            name = tmp.name
        try:
            with self.assertRaises(PolicyError):
                load_policy(name)
        finally:
            os.unlink(name)


class FloorsHold(unittest.TestCase):
    def setUp(self):
        self.policy = load_policy(str(POLICY_FILE))

    def test_payments_path_forces_strong_even_if_engine_says_cheap(self):
        tier, rule = self.policy.apply_floor("cheap", ["payments/ledger.py"])
        self.assertEqual((tier, rule), ("strong", "F1"))

    def test_auth_path_forces_strong(self):
        tier, rule = self.policy.apply_floor("cheap", ["src/auth/login.py"])
        self.assertEqual((tier, rule), ("strong", "F1"))

    def test_floor_never_lowers_a_tier(self):
        tier, rule = self.policy.apply_floor("strong", ["payments/ledger.py"])
        self.assertEqual((tier, rule), ("strong", None))

    def test_unrelated_path_leaves_the_engine_answer_alone(self):
        tier, rule = self.policy.apply_floor("cheap", ["docs/readme.md"])
        self.assertEqual((tier, rule), ("cheap", None))

    def test_text_in_the_path_name_alone_does_not_trigger_a_floor(self):
        tier, _ = self.policy.apply_floor("cheap", ["docs/payments_notes.md"])
        self.assertEqual(tier, "cheap")


if __name__ == "__main__":
    unittest.main()
