"""Tests for tools/make_results.py using small synthetic runs, plus the real smoke run as a cross-check.

Synthetic run: one call on each tier.
    strong call: prompt 1000 (cached 400), output 100 -> 600*0.30 + 400*0.03 + 100*2.50 = 180+12+250 = 442 (per 1M) = $0.000442
    cheap  call: prompt 2000 (cached 0),   output 500 -> 2000*0.06 + 0 + 500*0.20 = 120+100 = 220 (per 1M)        = $0.000220
Run from the plugin/ folder:  python3 -m unittest discover -s tests -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
REPO = PLUGIN.parent
sys.path.insert(0, str(PLUGIN))
sys.path.insert(0, str(REPO / "tools"))

import make_results as mr                      # noqa: E402
from router.policy import load_policy          # noqa: E402

POLICY = load_policy(str(REPO / "policy" / "policy.yaml"))
STRONG = "google/gemini-3.5-flash-lite"
CHEAP = "nvidia/nemotron-3.5-lightning-30b-a3b"


def write_run(folder: Path, task: str, reward, *, error=None, trace=False):
    folder.mkdir(parents=True, exist_ok=True)
    result = {"task_id": {"name": task},
              "verifier_result": {"rewards": {"reward": reward}} if reward is not None else None,
              "exception_info": error,
              "started_at": "2026-12-12T08:00:00Z", "finished_at": "2026-12-12T08:06:00Z",
              "agent_setup": {"started_at": "2026-12-12T08:00:00Z", "finished_at": "2026-12-12T08:05:00Z"},
              "agent_execution": {"started_at": "2026-12-12T08:05:00Z", "finished_at": "2026-12-12T08:05:40Z"}}
    (folder / "result.json").write_text(json.dumps(result))
    steps = [
        {"step_id": "1", "timestamp": "2026-12-12T08:05:00Z", "source": "user"},
        {"step_id": "2", "timestamp": "2026-12-12T08:05:02Z", "source": "agent", "model_name": STRONG,
         "metrics": {"prompt_tokens": 1000, "cached_tokens": 400, "completion_tokens": 100}},
        {"step_id": "3", "timestamp": "2026-12-12T08:05:06Z", "source": "agent", "model_name": CHEAP,
         "metrics": {"prompt_tokens": 2000, "cached_tokens": 0, "completion_tokens": 500}},
        {"step_id": "4", "timestamp": "2026-12-12T08:05:07Z", "source": "agent", "model_name": CHEAP,
         "metrics": {"prompt_tokens": 0, "cached_tokens": 0, "completion_tokens": 0}},   # empty trailing step
    ]
    (folder / "trajectory.json").write_text(json.dumps({"steps": steps}))
    if trace:
        recs = [{"decision": {"switched": False}, "outcome": None},
                {"decision": {"switched": True}, "outcome": None}]
        (folder / "trace.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))


class LoadRunTests(unittest.TestCase):
    def test_cost_is_priced_per_tier_and_empty_steps_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_run(Path(tmp), "t1", 1.0)
            run = mr.load_run(Path(tmp), POLICY)
        self.assertEqual(run["n_calls"], 2)
        self.assertAlmostEqual(run["cost_total"], 0.000442 + 0.000220, places=9)
        self.assertAlmostEqual(run["cost_cached"], 400 * 0.03 / 1e6, places=12)
        self.assertAlmostEqual(run["cache_hit_rate"], 400 / 3000)
        self.assertTrue(run["passed"])
        self.assertEqual(run["agent_seconds"], 40)
        self.assertEqual(run["setup_seconds"], 300)
        self.assertEqual(run["median_call_gap_seconds"], 3.0)      # gaps 2 s and 4 s

    def test_exception_or_partial_reward_is_not_a_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_run(Path(tmp) / "a", "t", 1.0, error={"type": "Timeout"})
            write_run(Path(tmp) / "b", "t", 0.5)
            write_run(Path(tmp) / "c", "t", None)
            self.assertFalse(mr.load_run(Path(tmp) / "a", POLICY)["passed"])
            self.assertFalse(mr.load_run(Path(tmp) / "b", POLICY)["passed"])
            self.assertFalse(mr.load_run(Path(tmp) / "c", POLICY)["passed"])

    def test_unknown_model_is_an_error_not_a_guess(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_run(Path(tmp), "t", 1.0)
            traj = json.loads((Path(tmp) / "trajectory.json").read_text())
            traj["steps"][1]["model_name"] = "other/model"
            (Path(tmp) / "trajectory.json").write_text(json.dumps(traj))
            with self.assertRaises(ValueError):
                mr.load_run(Path(tmp), POLICY)


class BestVersusATests(unittest.TestCase):
    def test_worse_cases_are_listed_and_a_clean_case_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "HELDOUT.md").write_text("1. task_one\n2. task_two\n")
            write_run(tmp / "runs" / "A" / "task_one", "task_one", 1.0)          # A passes, Best fails
            write_run(tmp / "runs" / "Best" / "task_one", "task_one", 0.0)
            write_run(tmp / "runs" / "A" / "task_two", "task_two", 0.0)          # same cost, both fail
            write_run(tmp / "runs" / "Best" / "task_two", "task_two", 0.0)
            text = mr.build(tmp / "runs", tmp / "HELDOUT.md", REPO / "policy" / "policy.yaml")
        self.assertIn("**task_one**: A passed, Best did not.", text)
        self.assertNotIn("**task_two**", text.split("## Where Best did worse than A")[1].split("##")[0])

    def test_no_pairs_yet(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "HELDOUT.md").write_text("1. task_one\n")
            text = mr.build(tmp / "runs", tmp / "HELDOUT.md", REPO / "policy" / "policy.yaml")
        self.assertIn("Not yet comparable", text)


class EndedOnErrorTests(unittest.TestCase):
    def test_a_last_call_with_stop_reason_error_is_flagged_and_shown_in_the_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "HELDOUT.md").write_text("1. task_one\n")
            write_run(tmp / "runs" / "A" / "task_one", "task_one", 0.0)
            traj_path = tmp / "runs" / "A" / "task_one" / "trajectory.json"
            traj = json.loads(traj_path.read_text())
            traj["steps"][-1]["extra"] = {"stop_reason": "error"}
            traj_path.write_text(json.dumps(traj))
            self.assertTrue(mr.load_run(traj_path.parent, POLICY)["ended_on_error"])
            text = mr.build(tmp / "runs", tmp / "HELDOUT.md", REPO / "policy" / "policy.yaml")
        self.assertIn("FAIL $0.0007 (ended on API error)", text)
        self.assertIn("ended on an API error | 1 | 0 | 0 |", text)

    def test_a_normal_run_is_not_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_run(Path(tmp), "t", 1.0)
            self.assertFalse(mr.load_run(Path(tmp), POLICY)["ended_on_error"])


class RoutedRunTests(unittest.TestCase):
    def test_routed_run_is_priced_from_the_trace_because_harbor_names_every_step_the_virtual_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            write_run(folder, "t", 1.0)
            traj = json.loads((folder / "trajectory.json").read_text())
            for step in traj["steps"]:
                if step["source"] == "agent":
                    step["model_name"] = "copperline/router"
            (folder / "trajectory.json").write_text(json.dumps(traj))
            usage = lambda tier, model, unc, cac, out: {"tier": tier, "model": model, "uncached_input_tokens": unc,
                                                        "cached_input_tokens": cac, "output_tokens": out}
            recs = [{"decision": {"switched": False}, "usage": usage("strong", "gemini-3.5-flash-lite", 600, 400, 100)},
                    {"decision": {"switched": True}, "usage": usage("cheap", "nvidia/nemotron-3.5-lightning-30b-a3b", 2000, 0, 500)},
                    {"decision": {"switched": False}, "usage": usage("strong", "gemini-3.5-flash-lite", 0, 0, 0)}]
            (folder / "trace.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
            run = mr.load_run(folder, POLICY)
        self.assertEqual(run["n_calls"], 2)                       # the empty call is not counted
        self.assertEqual(run["switches"], 1)
        self.assertAlmostEqual(run["cost_total"], 0.000442 + 0.000220, places=9)


class CollectTests(unittest.TestCase):
    def make_job(self, root: Path, reward):
        job = root / "job"
        write_run(job / "trial1", "copier-org__copier-2646", reward, trace=True)
        (job / "trial1" / "agent").mkdir()
        (job / "trial1" / "verifier").mkdir()
        (job / "trial1" / "agent" / "trajectory.json").write_text((job / "trial1" / "trajectory.json").read_text())
        (job / "trial1" / "agent" / "trace.jsonl").write_text((job / "trial1" / "trace.jsonl").read_text())
        (job / "trial1" / "verifier" / "reward.txt").write_text("1")
        return job

    def test_collect_copies_files_and_writes_the_verifier_result_into_the_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = self.make_job(Path(tmp), 1.0)
            runs = Path(tmp) / "runs"
            (dest,) = mr.collect(job, "Best", runs)
            self.assertEqual(dest, runs / "Best" / "copier-org__copier-2646")
            self.assertTrue((dest / "trajectory.json").exists())
            records = [json.loads(l) for l in (dest / "trace.jsonl").read_text().splitlines()]
            self.assertTrue(all(r["outcome"]["resolved"] is True for r in records))
            copy = Path(tmp) / "traces" / "Best__copier-org__copier-2646.jsonl"
            self.assertTrue(copy.exists(), "the trace is also copied to traces/")
            self.assertTrue(all(json.loads(l)["outcome"]["resolved"] is True for l in copy.read_text().splitlines()))
            with self.assertRaises(FileExistsError):
                mr.collect(job, "Best", runs)
            mr.collect(job, "Best", runs, force=True)

    def test_an_errored_trial_is_refused_unless_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / "job"
            write_run(job / "trial1", "copier-org__copier-2646", None, error={"exception_type": "NonZeroAgentExitCodeError"})
            runs = Path(tmp) / "runs"
            with self.assertRaises(RuntimeError):
                mr.collect(job, "A", runs)
            self.assertFalse((runs / "A").exists())
            mr.collect(job, "A", runs, allow_error=True)
            self.assertTrue((runs / "A" / "copier-org__copier-2646" / "result.json").exists())

    def test_bad_config_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                mr.collect(Path(tmp), "C", Path(tmp))


class BuildTests(unittest.TestCase):
    def test_missing_cells_are_marked_and_totals_come_from_found_runs_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "HELDOUT.md").write_text("1. task_one\n2. task_two\n")
            write_run(tmp / "runs" / "A" / "task_one", "task_one", 1.0)
            write_run(tmp / "runs" / "B" / "task_one", "task_one", 0.0)
            text = mr.build(tmp / "runs", tmp / "HELDOUT.md", REPO / "policy" / "policy.yaml")
        self.assertIn("| task_one | PASS $0.0007 | FAIL $0.0007 | MISSING |", text)
        self.assertIn("| task_two | MISSING | MISSING | MISSING |", text)
        self.assertIn("1 of 2 (1 runs found)", text)
        self.assertIn("n/a (0 passed", text)            # B passed nothing: no division by zero

    def test_heldout_ids_are_read_from_the_real_file(self):
        self.assertEqual(len(mr.heldout_ids(REPO / "HELDOUT.md")), 5)


class SmokeRunCrossCheck(unittest.TestCase):
    """The real smoke run: our pricing must equal what Harbor reported."""

    def test_reference_cost_matches_harbor(self):
        smoke = REPO / "evidence" / "smoke"
        if not (smoke / "trial_result.json").exists():
            self.skipTest("smoke evidence not present")
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "result.json").write_text((smoke / "trial_result.json").read_text())
            (Path(tmp) / "trajectory.json").write_text((smoke / "trajectory.json").read_text())
            run = mr.load_run(Path(tmp), POLICY)
        self.assertAlmostEqual(run["cost_total"], run["harbor_cost_usd"], places=8)
        self.assertEqual(sum(c["prompt"] for c in run["calls"]), run["harbor_tokens"]["n_input_tokens"])


if __name__ == "__main__":
    unittest.main()


class SessionLatency(unittest.TestCase):
    """Per-call latency comes from Pi's session file: entry timestamp minus message.timestamp."""

    def test_latency_is_entry_time_minus_request_start_for_assistant_messages_only(self):
        import json
        import tempfile
        lines = [
            {"type": "session", "timestamp": "2026-12-12T11:00:36.874Z"},
            {"type": "message", "timestamp": "2026-12-12T11:00:37.182Z", "message": {"role": "user", "timestamp": 1797073237179}},
            {"type": "message", "timestamp": "2026-12-12T11:00:42.609Z", "message": {"role": "assistant", "timestamp": 1797073237221}},
            {"type": "message", "timestamp": "2026-12-12T11:00:42.640Z", "message": {"role": "toolResult", "timestamp": 1797073242640}},
            {"type": "message", "timestamp": "2026-12-12T11:00:49.466Z", "message": {"role": "assistant", "timestamp": 1797073242643}},
        ]
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "s.jsonl"
            f.write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n", encoding="utf-8")
            got = mr.session_call_latencies(f)
        self.assertEqual(got, [5.388, 6.823])
