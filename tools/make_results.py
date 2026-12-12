"""Collect Harbor runs into runs/ and compute RESULTS.md from them. Nothing else produces a number.

Two commands (run from the repo root):

  python3 tools/make_results.py collect <harbor job folder> --config A|B|Best [--force]
      Copies each trial's evidence (a trial that ended with an exception is refused unless --allow-error) into runs/<config>/<task id>/ and, when the run has a router
      trace, writes the verifier's pass/fail into every record of that trace (the shim leaves it null) and copies
      it to traces/<config>__<task id>.jsonl.

  python3 tools/make_results.py build [--out RESULTS.md]
      Reads runs/<config>/<task id>/ for every held-out id (HELDOUT.md) and every config, and writes
      one table. A cell with no run folder prints MISSING; the script never fills a gap with a guess.

Costs are REFERENCE costs: tokens from each run's trajectory.json priced with policy/policy.yaml.
Actual spend is $0 (free tiers). Every figure comes from the files in runs/.
"""
import argparse
import json
import re
import shutil
import statistics
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "plugin"))

from router.estimator import Estimator          # noqa: E402
from router.policy import load_policy           # noqa: E402

CONFIGS = ("A", "B", "Best")
EVIDENCE_FILES = (("result.json", "result.json"),
                  ("agent/trajectory.json", "trajectory.json"),
                  ("agent/trace.jsonl", "trace.jsonl"),
                  ("verifier/reward.txt", "reward.txt"))


# ---------------------------------------------------------------- helpers

def heldout_ids(path: Path) -> List[str]:
    """The ids listed in HELDOUT.md, one per numbered line, in order."""
    ids = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\s*\d+[.)]\s+([A-Za-z0-9_.\-]+)\s*$", line)
        if match:
            ids.append(match.group(1))
    return ids


def _ts(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _seconds(start: Optional[str], end: Optional[str]) -> Optional[float]:
    return (_ts(end) - _ts(start)).total_seconds() if start and end else None


def tier_of(model_name: str, policy) -> str:
    """Which tier answered. Fails loudly on a model that is not in the policy."""
    for tier, spec in policy.models.items():
        if model_name == spec.id or model_name.endswith("/" + spec.id):
            return tier
    raise ValueError(f"model {model_name!r} is not in the policy; cannot price it")


# ---------------------------------------------------------------- collect

def collect(job_dir: Path, config: str, runs_dir: Path, force: bool = False, allow_error: bool = False,
            traces_dir: Optional[Path] = None) -> List[Path]:
    """Copy every trial of a Harbor job into runs/<config>/<task id>/. Returns the folders written."""
    if config not in CONFIGS:
        raise ValueError(f"config must be one of {CONFIGS}")
    written = []
    trials = sorted(p.parent for p in job_dir.glob("*/result.json"))
    if not trials:
        raise FileNotFoundError(f"no trial folders (with result.json) under {job_dir}")
    for trial in trials:
        result = json.loads((trial / "result.json").read_text(encoding="utf-8"))
        task = result["task_id"]["name"]
        if result.get("exception_info") and not allow_error:
            raise RuntimeError("trial %s ended with %s; not collected (pass --allow-error to keep an errored trial)"
                               % (trial.name, result["exception_info"].get("exception_type")))
        dest = runs_dir / config / task
        if dest.exists() and not force:
            raise FileExistsError(f"{dest} exists; pass --force to replace it")
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        for src_rel, dst_name in EVIDENCE_FILES:
            if (trial / src_rel).exists():
                shutil.copyfile(trial / src_rel, dest / dst_name)
        (dest / "SOURCE.txt").write_text(f"harbor job folder: {job_dir.name}\ntrial: {trial.name}\n",
                                         encoding="utf-8")
        write_call_latency(trial, dest)
        receipt = extract_receipt(trial / "agent" / "pi.txt")
        if receipt:                               # the end-of-task receipt the plugin prints (Best runs only)
            (dest / "receipt.txt").write_text(receipt, encoding="utf-8")
        merge_outcome(dest)
        if (dest / "trace.jsonl").exists():       # the required traces/ folder: one JSONL file per run, outcome merged
            target = (traces_dir if traces_dir is not None else runs_dir.parent / "traces") / f"{config}__{task}.jsonl"
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(dest / "trace.jsonl", target)
        written.append(dest)
    return written


def session_call_latencies(session_file: Path) -> List[float]:
    """Seconds each model call took, from Pi's session file (one JSON object per line).

    An assistant entry carries two times: the entry's own `timestamp` (written when the call finished) and
    `message.timestamp` (milliseconds, set when the request started). Their difference is the call's duration.
    The same method works for every configuration; for Best it matches the router trace's latency to within 0.1 s.
    """
    out: List[float] = []
    for line in session_file.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        m = e.get("message") or {}
        if e.get("type") == "message" and m.get("role") == "assistant" and m.get("timestamp") and e.get("timestamp"):
            out.append(round(_ts(e["timestamp"]).timestamp() - m["timestamp"] / 1000.0, 3))
    return out


def write_call_latency(trial: Path, dest: Path) -> bool:
    """Write dest/call_latency.json from the trial's Pi session file. False when there is no session file."""
    sessions = sorted((trial / "agent" / "pi" / "sessions").glob("*.jsonl"))
    if not sessions:
        return False
    secs = session_call_latencies(sessions[0])
    (dest / "call_latency.json").write_text(json.dumps(
        {"method": "assistant entry timestamp minus message.timestamp, from Pi's session file",
         "source": sessions[0].name, "seconds": secs}, indent=1) + "\n", encoding="utf-8")
    return True


def backfill_latency(runs_dir: Path, jobs_dir: Path) -> List[Path]:
    """Write call_latency.json for runs collected before this existed, using the job named in SOURCE.txt."""
    done = []
    for src in sorted(runs_dir.glob("*/*/SOURCE.txt")):
        info = dict(line.split(": ", 1) for line in src.read_text(encoding="utf-8").splitlines() if ": " in line)
        trial = jobs_dir / info.get("harbor job folder", "?") / info.get("trial", "?")
        if write_call_latency(trial, src.parent):
            done.append(src.parent)
    return done


def extract_receipt(pi_log: Path) -> str:
    """The plugin prints its receipt to stderr at shutdown: copy it from Pi's log, from its heading to its last line."""
    if not pi_log.exists():
        return ""
    lines = pi_log.read_text(encoding="utf-8", errors="replace").splitlines()
    for i, line in enumerate(lines):
        if line.strip() == "Routing receipt":
            for j in range(i, min(i + 40, len(lines))):
                if lines[j].startswith("Estimated ") and " from routing:" in lines[j]:
                    return "\n".join(lines[i:j + 1]) + "\n"
    return ""


def merge_outcome(run_dir: Path) -> None:
    """Write the verifier's result into every record of the run's trace (if it has one)."""
    trace = run_dir / "trace.jsonl"
    if not trace.exists():
        return
    summary = load_run(run_dir, policy=None)
    outcome = {"resolved": summary["passed"], "reward": summary["reward"],
               "source": "harbor verifier reward.txt / result.json"}
    records = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines() if line.strip()]
    for rec in records:
        rec["outcome"] = outcome
    trace.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in records), encoding="utf-8")


# ---------------------------------------------------------------- read one run

def load_run(run_dir: Path, policy) -> Dict[str, Any]:
    """Everything the results table needs from one collected run. `policy` may be None (no pricing)."""
    result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    rewards = ((result.get("verifier_result") or {}).get("rewards")) or {}
    reward = rewards.get("reward")
    out: Dict[str, Any] = {
        "task": result["task_id"]["name"],
        "error": result.get("exception_info"),
        "reward": reward,
        "passed": bool(reward is not None and reward >= 1.0 and not result.get("exception_info")),
        "agent_seconds": _seconds((result.get("agent_execution") or {}).get("started_at"),
                                  (result.get("agent_execution") or {}).get("finished_at")),
        "setup_seconds": _seconds((result.get("agent_setup") or {}).get("started_at"),
                                  (result.get("agent_setup") or {}).get("finished_at")),
        "total_seconds": _seconds(result.get("started_at"), result.get("finished_at")),
        "harbor_cost_usd": (result.get("agent_result") or {}).get("cost_usd"),
        "harbor_tokens": {k: (result.get("agent_result") or {}).get(k)
                          for k in ("n_input_tokens", "n_cache_tokens", "n_output_tokens")},
    }
    traj_path = run_dir / "trajectory.json"
    calls, gaps = [], []
    ended_on_error = False
    if traj_path.exists():
        steps = json.loads(traj_path.read_text(encoding="utf-8"))["steps"]
        agent_steps = [st for st in steps if st.get("source") == "agent"]
        if agent_steps:                          # the session's last model call failed with an API error
            ended_on_error = (agent_steps[-1].get("extra") or {}).get("stop_reason") == "error"
        prev_ts = None
        for step in steps:
            ts = _ts(step["timestamp"]) if step.get("timestamp") else None
            metrics = step.get("metrics") or {}
            if step.get("source") == "agent" and metrics.get("prompt_tokens"):
                calls.append({"model": step.get("model_name"),
                              "prompt": metrics["prompt_tokens"],
                              "cached": metrics.get("cached_tokens") or 0,
                              "output": metrics.get("completion_tokens") or 0})
                if ts and prev_ts:
                    gaps.append((ts - prev_ts).total_seconds())
            prev_ts = ts or prev_ts
    out["trace_decisions"] = None
    out["switches"] = None
    out["median_call_latency_seconds"] = None     # the router trace's own latency (Best only)
    out["call_latencies"] = None                  # per-call seconds from Pi's session file (every configuration)
    lat_file = run_dir / "call_latency.json"
    if lat_file.exists():
        out["call_latencies"] = json.loads(lat_file.read_text(encoding="utf-8"))["seconds"]
    trace = run_dir / "trace.jsonl"
    if trace.exists():
        records = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines() if line.strip()]
        out["trace_decisions"] = len(records)
        out["switches"] = sum(1 for r in records if r["decision"]["switched"])
        # Harbor labels every step of a routed run with the virtual model's name, so it cannot say which
        # model answered. The trace records the answering tier per call: price a routed run from it.
        traced = [r["usage"] for r in records if r.get("usage")]
        lats = [u["latency_seconds"] for u in traced if u.get("latency_seconds") is not None]
        out["median_call_latency_seconds"] = statistics.median(lats) if lats else None
        out["trace_latencies"] = [round(x, 3) for x in lats]
        calls = [{"model": u["model"], "tier": u["tier"],
                  "prompt": u["uncached_input_tokens"] + u["cached_input_tokens"],
                  "cached": u["cached_input_tokens"], "output": u["output_tokens"]}
                 for u in traced if u["uncached_input_tokens"] + u["cached_input_tokens"] > 0]
    out["ended_on_error"] = ended_on_error
    out["calls"] = calls
    out["n_calls"] = len(calls)
    out["median_call_gap_seconds"] = statistics.median(gaps) if gaps else None
    if policy is not None:
        est = Estimator(policy)
        unc = cac = outp = 0.0
        prompt_total = cached_total = 0
        for call in calls:
            tier = call.get("tier") or tier_of(call["model"], policy)
            uncached = call["prompt"] - call["cached"]
            m = policy.models[tier]
            unc += uncached * m.input / 1e6
            cac += call["cached"] * m.cached_input / 1e6
            outp += call["output"] * m.output / 1e6
            prompt_total += call["prompt"]
            cached_total += call["cached"]
        out.update(cost_uncached=unc, cost_cached=cac, cost_output=outp, cost_total=unc + cac + outp,
                   cache_hit_rate=(cached_total / prompt_total) if prompt_total else None)
    return out


# ---------------------------------------------------------------- build RESULTS.md

def _money(x: Optional[float]) -> str:
    return "n/a" if x is None else f"${x:.4f}"


def _num(x: Optional[float], digits: int = 1) -> str:
    return "n/a" if x is None else f"{x:.{digits}f}"


def cell(run: Optional[Dict[str, Any]]) -> str:
    if run is None:
        return "MISSING"
    if run["error"]:
        return "ERROR (not counted as passed)"
    flag = " (ended on API error)" if run.get("ended_on_error") else ""
    return f"{'PASS' if run['passed'] else 'FAIL'} {_money(run.get('cost_total'))}{flag}"


def build(runs_dir: Path, heldout: Path, policy_path: Path) -> str:
    policy = load_policy(str(policy_path))
    ids = heldout_ids(heldout)
    if not ids:
        raise ValueError(f"no ids found in {heldout}")
    grid: Dict[str, Dict[str, Optional[Dict[str, Any]]]] = {c: {} for c in CONFIGS}
    for config in CONFIGS:
        for task in ids:
            d = runs_dir / config / task
            grid[config][task] = load_run(d, policy) if (d / "result.json").exists() else None

    lines = ["# RESULTS", "",
             "Generated by `tools/make_results.py build` from the run folders in `runs/`. Do not edit by hand.",
             "A cell that says MISSING has no run folder behind it. Costs are **reference costs**: each run's",
             "tokens priced at the published prices in `policy/policy.yaml`. Actual spend was $0 (free tiers).",
             "Config A is pinned to the strong model, B to the cheap model, Best is Pi with the plugin.", "",
             "## Per task: result and reference cost", "",
             "| Held-out id | A | B | Best |", "|---|---|---|---|"]
    for task in ids:
        lines.append(f"| {task} | " + " | ".join(cell(grid[c][task]) for c in CONFIGS) + " |")

    lines += ["", "## Per configuration", "",
              "| Figure | A | B | Best |", "|---|---|---|---|"]

    def row(label: str, fn) -> None:
        lines.append(f"| {label} | " + " | ".join(fn([r for r in grid[c].values() if r]) for c in CONFIGS) + " |")

    def passed_of(runs): return f"{sum(r['passed'] for r in runs)} of {len(ids)} ({len(runs)} runs found)"

    def per_pass(runs):
        n = sum(r["passed"] for r in runs)
        total = sum(r["cost_total"] for r in runs)
        return _money(total / n) if n else f"n/a (0 passed; total {_money(total)})"

    def split(key):
        return lambda runs: _money(sum(r[key] for r in runs)) if runs else "n/a"

    def split_per_pass(key):
        def fn(runs):
            n = sum(r["passed"] for r in runs)
            return _money(sum(r[key] for r in runs) / n) if n else "n/a (0 passed)"
        return fn

    def hit(runs):
        p = sum(c["prompt"] for r in runs for c in r["calls"])
        k = sum(c["cached"] for r in runs for c in r["calls"])
        return f"{100 * k / p:.1f}%" if p else "n/a"

    def med(key):
        def fn(runs):
            vals = [r[key] for r in runs if r[key] is not None]
            return _num(statistics.median(vals)) if vals else "n/a"
        return fn

    def gap(runs):
        vals = [r["median_call_gap_seconds"] for r in runs if r["median_call_gap_seconds"] is not None]
        return _num(statistics.median(vals), 2) if vals else "n/a"

    def switches(runs, pinned=False):
        vals = [r["switches"] for r in runs if r["switches"] is not None]
        if vals:
            return str(sum(vals))
        return "0 (pinned: no router)" if pinned and runs else "n/a"

    row("Tasks passed", passed_of)
    row("Runs whose last model call ended on an API error", lambda runs: str(sum(bool(r["ended_on_error"]) for r in runs)))
    row("Reference cost per passed task", per_pass)
    row("Reference cost per passed task: uncached input", split_per_pass("cost_uncached"))
    row("Reference cost per passed task: cached input", split_per_pass("cost_cached"))
    row("Reference cost per passed task: output", split_per_pass("cost_output"))
    row("Reference cost, uncached input (all runs)", split("cost_uncached"))
    row("Reference cost, cached input (all runs)", split("cost_cached"))
    row("Reference cost, output (all runs)", split("cost_output"))
    row("Cache hit rate (cached / prompt tokens)", hit)
    row("Median seconds between model calls (includes tool time)", gap)
    def latency(runs):
        pooled = [x for r in runs if r.get("call_latencies") for x in r["call_latencies"]]
        return _num(statistics.median(pooled), 2) if pooled else "not logged"

    def wall(runs):
        vals = [r["agent_seconds"] + r["setup_seconds"] for r in runs
                if r["agent_seconds"] is not None and r["setup_seconds"] is not None]
        return _num(statistics.median(vals)) if vals else "n/a"

    row("Median latency per model call, seconds (all calls of all runs pooled; from Pi's session file)", latency)
    row("Median wall-clock seconds per task (setup + agent)", wall)
    row("Median agent seconds per task (excludes setup)", med("agent_seconds"))
    row("Median setup seconds per task", med("setup_seconds"))
    lines.append("| Switches (Best: from traces; A and B are pinned to one model) | " + " | ".join(
        switches([r for r in grid[c].values() if r], pinned=(c != "Best")) for c in CONFIGS) + " |")

    # Where Best did worse than A, computed from the runs (the rubric asks for this to be stated plainly).
    lines += ["", "## Where Best did worse than A", ""]
    worse = []
    for task in ids:
        a, b = grid["A"][task], grid["Best"][task]
        if a is None or b is None:
            continue
        if a["passed"] and not b["passed"]:
            worse.append(f"- **{task}**: A passed, Best did not.")
        if b.get("cost_total") is not None and a.get("cost_total") is not None and b["cost_total"] > a["cost_total"]:
            worse.append(f"- **{task}**: Best cost more than A ({_money(b['cost_total'])} against {_money(a['cost_total'])}).")
        if b.get("ended_on_error"):
            worse.append(f"- **{task}**: Best's last model call ended on an API error, so the run may have stopped early. "
                         f"Model calls with tokens: {b['n_calls']}; cost {_money(b['cost_total'])} (it leaves out the failed call). "
                         f"A's cost on this task was {_money(a['cost_total'])}.")
    both = [t for t in ids if grid["A"][t] and grid["Best"][t]]
    if not both:
        lines.append("Not yet comparable: no task has both an A run and a Best run.")
    elif worse:
        lines += [f"Compared on {len(both)} task(s) that have both runs:", ""] + worse
    else:
        lines.append(f"On the {len(both)} task(s) that have both runs, Best was no worse than A on pass/fail or on reference cost.")

    # The fair cost comparison: only tasks that BOTH A and Best passed (a failed task's spend, and a run cut short
    # by an API error, would otherwise flatter or penalise the per-passed-task figure).
    solved = [t for t in both if grid["A"][t]["passed"] and grid["Best"][t]["passed"]]
    if solved:
        ca = sum(grid["A"][t]["cost_total"] for t in solved)
        cb = sum(grid["Best"][t]["cost_total"] for t in solved)
        lines += ["", f"On the {len(solved)} task(s) that both A and Best passed ({', '.join(solved)}), A cost {_money(ca)} in total "
                      f"and Best {_money(cb)}: Best was {abs(100 * (cb - ca) / ca):.1f}% {'lower' if cb < ca else 'higher'}. "
                      "The per-passed-task figures in the table above also count the cost of failed tasks and of runs cut short by an "
                      "API error, so they are not a like-for-like saving."]

    diffs = []
    for r in (r for r in grid["Best"].values() if r):
        tr = r.get("trace_latencies")
        if tr and r.get("call_latencies") and len(tr) == len(r["call_latencies"]):
            diffs += [abs(a - b) for a, b in zip(tr, r["call_latencies"])]
    validation = (f"For Best the same figure can be read from the router trace: over {len(diffs)} calls the two differ by at most "
                  f"{max(diffs):.2f} s." if diffs else "")

    lines += ["", "## How these were computed", "",
              "- Passed means the Harbor verifier gave reward 1.0 and the trial had no exception.",
              "- Tokens come from each run's `trajectory.json` (one entry per model call). For a routed run Harbor",
              "  cannot say which model answered, so the router's `trace.jsonl` supplies the tier of each call.",
              "  Each call is priced at its own tier's price.",
              "- Reference cost per passed task = the total reference cost of all five runs of that configuration (failed",
              "  tasks included) divided by the number of tasks it passed; the uncached, cached and output rows split that figure.",
              "- Median latency per model call = the median over all calls of all runs of a configuration of (the time Pi wrote the",
              "  model's answer minus the time it sent the request), both read from Pi's session file (`call_latency.json` in each run folder).",
              "  " + validation,
              "- Seconds between calls are gaps between step timestamps, so they include tool execution time.",
              "- Single run per task and configuration; see KNOWN_GAPS.md.", ""]
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("job_dir", type=Path)
    c.add_argument("--config", required=True, choices=CONFIGS)
    c.add_argument("--force", action="store_true")
    c.add_argument("--allow-error", action="store_true", help="also collect a trial that ended with an exception")
    c.add_argument("--runs", type=Path, default=REPO / "runs")
    f = sub.add_parser("backfill-latency", help="write call_latency.json into runs collected before it existed")
    f.add_argument("--runs", type=Path, default=REPO / "runs")
    f.add_argument("--jobs", type=Path, default=REPO / "jobs")
    b = sub.add_parser("build")
    b.add_argument("--runs", type=Path, default=REPO / "runs")
    b.add_argument("--heldout", type=Path, default=REPO / "HELDOUT.md")
    b.add_argument("--policy", type=Path, default=REPO / "policy" / "policy.yaml")
    b.add_argument("--out", type=Path, default=REPO / "RESULTS.md")
    args = ap.parse_args(argv)
    if args.cmd == "collect":
        for path in collect(args.job_dir, args.config, args.runs, args.force, args.allow_error):
            print("collected", path)
    elif args.cmd == "backfill-latency":
        for path in backfill_latency(args.runs, args.jobs):
            print("wrote call_latency.json in", path)
    else:
        args.out.write_text(build(args.runs, args.heldout, args.policy), encoding="utf-8")
        print("wrote", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
