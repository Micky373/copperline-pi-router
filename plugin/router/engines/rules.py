"""Engine 1: a no-LLM engine. A small logistic score over session features.

It calls no model and no network. It never reads the request text (`EngineInput.prompt`),
so a sentence hidden in a ticket cannot move it. It only ADVISES: the policy applies the
floors and the stay-vs-switch pricing after this answer.

The weights below are hand-set STARTING values, to be tuned on non-held-out tasks only.
They are not fitted to any data yet, and DESIGN.md / KNOWN_GAPS.md say so.
"""
import math
from typing import Dict, List, Tuple

from ..types import Engine, EngineAdvice, EngineInput

# z = BIAS + sum(weight * feature). p = 1 / (1 + e^-z) is the probability the work needs the strong model.
BIAS = -0.8
WEIGHTS = {
    "failed_commands_in_window": 0.9,   # failing commands or tests: the task is harder than it looked
    "same_file_edits": 0.7,             # the same file edited again and again: stuck in a loop
    "call_index_capped": 0.02,          # a long session tends to be a hard one (capped at 40 calls)
    "quiet_calls": -0.15,               # calm calls in a row: things are going well
}
CALL_INDEX_CAP = 40
STRONG_AT = 0.5        # p at or above this advises the strong tier
HIGH_EFFORT_AT = 0.85  # p at or above this also advises high effort


def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-z))


class RulesEngine(Engine):
    name = "rules"

    def advise(self, request: EngineInput) -> EngineAdvice:
        f = request.features
        values: Dict[str, float] = {
            "failed_commands_in_window": float(f.failed_commands_in_window),
            "same_file_edits": float(f.same_file_edits),
            "call_index_capped": float(min(f.call_index, CALL_INDEX_CAP)),
            "quiet_calls": float(f.quiet_calls),
        }
        terms: List[Tuple[str, float]] = [(k, WEIGHTS[k] * v) for k, v in values.items()]
        z = BIAS + sum(t for _, t in terms)
        p = _sigmoid(z)

        tier = "strong" if p >= STRONG_AT else "cheap"
        if p >= HIGH_EFFORT_AT:
            effort = "high"
        elif p >= STRONG_AT:
            effort = "medium"
        else:
            effort = "low"
        confidence = max(p, 1.0 - p)

        # The biggest contributors, so /route can say why in plain words.
        top = sorted(terms, key=lambda kv: abs(kv[1]), reverse=True)[:2]
        why = ", ".join("%s %+.2f" % (name, contribution) for name, contribution in top)
        reason = "p(strong)=%.2f from features: %s" % (p, why)
        return EngineAdvice(tier=tier, effort=effort, confidence=round(confidence, 4), reason=reason)
