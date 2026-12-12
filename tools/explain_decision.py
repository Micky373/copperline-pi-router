"""Explain routing decisions from a Best trace in plain words: which model ran, why, and what staying would have cost.

    python3 tools/explain_decision.py traces/Best__<task id>.jsonl --index 6      # one decision (0-based)
    python3 tools/explain_decision.py traces/Best__<task id>.jsonl --sample 5     # five decisions, spread evenly
    python3 tools/explain_decision.py traces/Best__<task id>.jsonl --switches     # every decision that switched

Every figure is read from the record itself; nothing is recomputed here. In a record, `estimate.stay_usd` is the
priced cost of the next call on the PREVIOUS model and `estimate.switch_usd` the cost on the OTHER model
(cache cold), so for a switch "staying would have cost" is `stay_usd`, and `usage.reference_cost_usd` is what the
call that actually ran reported.
"""
import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List


def load(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def explain(rec: Dict[str, Any]) -> str:
    d, p, u = rec["decision"], rec["policy"], rec.get("usage")
    lines = []
    if rec.get("level") == "subtask":
        verb = "was refused" if d.get("refused") else "ran on %s" % d["model"]
        lines.append("Decision %d (sub-task): the sub-task %s, rule %s." % (rec["decision_index"], verb, p["rule"]))
        lines.append("  Why: %s" % p["note"])
        lines.append("  It starts in a fresh context (only the spec), so nothing was cached. Spec size: about %d tokens."
                     % rec["subtask"]["spec_tokens"])
        if u:
            lines.append("  It reported a reference cost of $%.5f (%d uncached, %d cached input tokens, %d output)."
                         % (u["reference_cost_usd"], u["uncached_input_tokens"], u["cached_input_tokens"], u["output_tokens"]))
        return "\n".join(lines)

    e = rec["estimate"]
    ran = u["model"] if u else d["model"] + " (the call never reported usage)"
    action = "switched from the %s model to the %s model" % (d["from_tier"], d["to_tier"]) if d["switched"] \
        else "stayed on the %s model" % d["to_tier"]
    lines.append("Decision %d: %s. The model that ran was %s." % (rec["decision_index"], action, ran))
    lines.append("  Why: rule %s. %s" % (p["rule"], p["note"]))
    eng = rec.get("engine")
    if eng:
        out = eng["output"]
        lines.append("  Engine '%s' advised the %s model at confidence %.2f: %s"
                     % (eng["name"], out["tier"], out["confidence"], out["reason"]))
    warm = "warm" if e["cache_warm"] else "cold"
    other = e["priced_target_tier"]
    lines.append("  Price check for the next call (cache %s): staying on the %s model would have cost $%.5f; "
                 "moving to the %s model would have cost $%.5f."
                 % (warm, d["from_tier"], e["stay_usd"], other, e["switch_usd"]))
    if e.get("payback_calls") is not None:
        lines.append("  A move would pay back its cache cost after about %.1f calls." % e["payback_calls"])
    if u:
        lines.append("  The call that ran reported $%.5f (%d uncached, %d cached input tokens, %d output)."
                     % (u["reference_cost_usd"], u["uncached_input_tokens"], u["cached_input_tokens"], u["output_tokens"]))
        chk = rec.get("estimate_check") or {}
        if chk.get("ratio") is not None:
            lines.append("  Estimate check: reported / estimated = %.2f." % chk["ratio"])
    return "\n".join(lines)


def pick(records: List[Dict[str, Any]], args) -> List[Dict[str, Any]]:
    if args.index is not None:
        return [r for r in records if r["decision_index"] == args.index]
    if args.switches:
        return [r for r in records if r["decision"]["switched"]]
    n = min(args.sample, len(records))
    if n <= 0:
        return []
    step = (len(records) - 1) / max(n - 1, 1)
    return [records[round(i * step)] for i in range(n)]


def main(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("trace", type=Path)
    ap.add_argument("--index", type=int)
    ap.add_argument("--sample", type=int, default=5)
    ap.add_argument("--switches", action="store_true")
    args = ap.parse_args(argv)
    chosen = pick(load(args.trace), args)
    if not chosen:
        print("no matching decision")
        return 1
    print("\n\n".join(explain(r) for r in chosen))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
