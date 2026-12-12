"""Tests for tools/brier.py. Worked example: P = 0.15, 0.45, 0.55 with outcomes 0, 1, 1 gives
(0.15^2 + 0.55^2 + 0.45^2) / 3 = (0.0225 + 0.3025 + 0.2025) / 3 = 0.17583...
Run from plugin/:  python3 -m unittest discover -s tests -v
"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

import brier   # noqa: E402


class BrierTests(unittest.TestCase):
    def test_reads_the_committed_predictions(self):
        self.assertEqual(brier.read_predictions(REPO / "PREDICTIONS.md"),
                         {"copperline-floor-dropped": 0.15, "copperline-meter-cached-blind": 0.45,
                          "copperline-subtask-fanout": 0.55})

    def test_worked_example(self):
        preds = brier.read_predictions(REPO / "PREDICTIONS.md")
        out = {"copperline-floor-dropped": {"happened": False, "evidence": "x"},
               "copperline-meter-cached-blind": {"happened": True, "evidence": "x"},
               "copperline-subtask-fanout": {"happened": True, "evidence": "x"}}
        score, rows = brier.brier(preds, out)
        self.assertAlmostEqual(score, 0.52750 / 3, places=9)
        self.assertEqual([r[2] for r in rows], [0, 1, 1])

    def test_a_missing_outcome_or_missing_evidence_is_refused(self):
        preds = {"a": 0.5, "b": 0.5}
        with self.assertRaises(ValueError):
            brier.brier(preds, {"a": {"happened": True, "evidence": "x"}})
        with self.assertRaises(ValueError):
            brier.brier(preds, {"a": {"happened": True, "evidence": "x"}, "b": {"happened": False, "evidence": " "}})


if __name__ == "__main__":
    unittest.main()
