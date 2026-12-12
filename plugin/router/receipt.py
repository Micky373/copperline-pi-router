"""The end-of-task receipt and the /route explanation, both built from the trace records.

Nothing here is measured separately: every figure follows from the records in the trace.

The "if pinned to the strong model" figure is an ESTIMATE and is labelled as one. It re-prices
the same tokens on the strong model assuming its cache would have stayed warm the whole time
(each call re-reads the previous call's whole prompt from cache), because a pinned session never
loses its cache to a switch.
"""
import statistics
from typing import Any, Dict, List

from .estimator import Estimator, convert_tokens


def build_receipt(records: List[Dict[str, Any]], estimator: Estimator) -> Dict[str, Any]:
    done_all = [r for r in records if r.get("usage")]
    done = [r for r in done_all if r.get("level") != "subtask"]          # the main agent's own calls
    subs = [r for r in records if r.get("level") == "subtask"]
    strong_id = estimator.policy.models["strong"].id

    mix: Dict[str, Dict[str, float]] = {}
    for r in done_all:
        u = r["usage"]
        row = mix.setdefault(u["model"], {"calls": 0, "cost_usd": 0.0})
        row["calls"] += 1
        row["cost_usd"] += u["reference_cost_usd"]

    cached = sum(r["usage"]["cached_input_tokens"] for r in done_all)
    uncached = sum(r["usage"]["uncached_input_tokens"] for r in done_all)
    actual = sum(r["usage"]["reference_cost_usd"] for r in done_all)

    # Estimate of staying pinned to the strong model, with a warm cache after the first call.
    pinned = 0.0
    previous_total = 0.0
    for r in done:
        u = r["usage"]
        total = convert_tokens(u["uncached_input_tokens"] + u["cached_input_tokens"], u["tier"], "strong")
        cached_part = min(previous_total, total)
        pinned += estimator.reported_cost("strong", int(round(total - cached_part)),
                                          int(round(cached_part)), u["output_tokens"])
        previous_total = total

    # A sub-task starts in a fresh context, so its tokens are re-priced on the strong model without the main
    # session's warm cache (cached tokens it reported itself are kept).
    for r in subs:
        u = r.get("usage")
        if u:
            pinned += estimator.reported_cost(
                "strong", int(round(convert_tokens(u["uncached_input_tokens"], u["tier"], "strong"))),
                int(round(convert_tokens(u["cached_input_tokens"], u["tier"], "strong"))), u["output_tokens"])

    latencies = [r["usage"]["latency_seconds"] for r in done]
    return {
        "calls": len(done),
        "subtasks": {"count": len(subs), "refused": sum(1 for r in subs if r["decision"].get("refused")),
                     "reference_cost_usd": sum(r["usage"]["reference_cost_usd"] for r in subs if r.get("usage"))},
        "switches": sum(1 for r in records if r["decision"]["switched"]),
        "model_mix": mix,
        "reference_cost_usd": actual,
        "cache_hit_rate": (cached / (cached + uncached)) if (cached + uncached) else None,
        "median_call_latency_seconds": statistics.median(latencies) if latencies else None,
        # Rule L1: the latency target is checked here, in the receipt. It is reported, not enforced.
        "latency_target_seconds": estimator.policy.latency_target_seconds_per_call,
        "calls_over_latency_target": sum(1 for x in latencies if x > estimator.policy.latency_target_seconds_per_call),
        "pinned_strong_model": strong_id,
        "estimated_pinned_cost_usd": pinned,                 # an estimate, not a measurement
        "estimated_saving_usd": pinned - actual,             # negative when routing cost more
        "actual_spend_usd": 0.0,                             # free tiers
    }


def format_receipt(receipt: Dict[str, Any]) -> str:
    lines = ["Routing receipt", "---------------"]
    lines.append("Calls: %d    Switches: %d" % (receipt["calls"], receipt["switches"]))
    sub = receipt.get("subtasks") or {}
    if sub.get("count"):
        lines.append("Sub-tasks: %d (%d refused), $%.4f reference, each in a fresh context"
                     % (sub["count"], sub["refused"], sub["reference_cost_usd"]))
    for model, row in sorted(receipt["model_mix"].items()):
        lines.append("  %-42s %3d calls  $%.4f reference" % (model, row["calls"], row["cost_usd"]))
    rate = receipt["cache_hit_rate"]
    lines.append("Cache hit rate: %s" % ("n/a" if rate is None else "%.1f%%" % (100 * rate)))
    lat = receipt["median_call_latency_seconds"]
    lines.append("Median time per call: %s (target %.0f s per call, %d calls over it)" % (
        "n/a" if lat is None else "%.1f s" % lat, receipt["latency_target_seconds"],
        receipt["calls_over_latency_target"]))
    lines.append("Reference cost (what these tokens would cost at list prices): $%.4f" % receipt["reference_cost_usd"])
    lines.append("Actual spend: $%.2f (free tiers)" % receipt["actual_spend_usd"])
    lines.append("ESTIMATE, not a measurement: pinned to %s the same work would cost about $%.4f"
                 % (receipt["pinned_strong_model"], receipt["estimated_pinned_cost_usd"]))
    saving = receipt["estimated_saving_usd"]
    lines.append("Estimated %s from routing: $%.4f" % ("saving" if saving >= 0 else "extra cost", abs(saving)))
    return "\n".join(lines)


def explain_latest(records: List[Dict[str, Any]], how_many: int = 3) -> str:
    """Plain-words answer for /route: what the router did on the latest calls, and why."""
    if not records:
        return "The router has not made a decision yet."
    lines = []
    for r in records[-how_many:]:
        d, p, e = r["decision"], r["policy"], r["estimate"]
        if r.get("level") == "subtask":
            lines.append("Sub-task: %s on %s (rule %s). %s" % ("refused" if d.get("refused") else "ran", d["model"], p["rule"], p["note"]))
            continue
        verb = "switched to" if d["switched"] else "stayed on"
        line = "Call %d: %s %s (rule %s). %s" % (r["decision_index"] + 1, verb, d["model"], p["rule"], p["note"])
        if e["stay_usd"] != e["switch_usd"]:
            line += " Priced: stay $%.4f, switch $%.4f." % (e["stay_usd"], e["switch_usd"])
        lines.append(line)
    return "\n".join(lines)
