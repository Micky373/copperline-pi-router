"""One JSONL record per decision.

A record holds: the engine's inputs and output, the policy rule that fired, the stay and
switch estimates, the usage the provider actually reported, a check of estimate against
reported cost, and the task's outcome.

Writing is append-only while the task runs: a decision is written when its call finishes
(so usage is known). When the task ends, finalize() sets the outcome on every record by
rewriting the file atomically. If the process dies first, the records exist with outcome null.
"""
import hashlib
import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .estimator import CallProfile, Estimator
from .types import Decision, EngineAdvice, SessionFeatures

SCHEMA_VERSION = 1
PROMPT_EXCERPT_CHARS = 200


@dataclass
class Usage:
    """What the provider reported for one finished call."""
    tier: str                       # the tier that actually answered
    uncached_input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    latency_seconds: float


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _other(tier: str) -> str:
    return "cheap" if tier == "strong" else "strong"


class TraceWriter:
    def __init__(self, path: str, estimator: Estimator, task_id: str, config: str):
        self.path = path
        self.estimator = estimator
        self.task_id = task_id
        self.config = config
        self._pending: Optional[Dict[str, Any]] = None
        self._index = 0
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)

    # ---------- before the call ----------

    def begin_decision(self, features: SessionFeatures, prompt: Optional[str], engine_name: str,
                       advice: EngineAdvice, decision: Decision, profile: CallProfile) -> None:
        """Remember a decision. It is written when its call's usage arrives."""
        self._flush_pending_without_usage()
        policy = self.estimator.policy
        target = decision.tier if decision.switched else _other(features.current_tier)
        text = prompt or ""
        self._pending = {
            "schema": SCHEMA_VERSION,
            "task_id": self.task_id,
            "config": self.config,
            "decision_index": self._index,
            "ts_utc": _now(),
            "engine": {
                "name": engine_name,
                "input": {
                    "features": asdict(features),
                    "prompt_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None,
                    "prompt_excerpt": text[:PROMPT_EXCERPT_CHARS] if text else None,
                },
                "output": asdict(advice),
            },
            "policy": {"version": policy.version, "rule": decision.rule, "note": decision.note},
            "decision": {
                "from_tier": features.current_tier,
                "to_tier": decision.tier,
                "model": policy.models[decision.tier].id,
                "effort": decision.effort,
                "switched": decision.switched,
            },
            "estimate": {
                "stay_usd": decision.estimate.stay_usd,
                "switch_usd": decision.estimate.switch_usd,
                "cache_warm": decision.estimate.cache_warm,
                "payback_calls": self.estimator.payback_calls(profile, target),
                "priced_target_tier": target,
            },
            "usage": None,
            "estimate_check": None,
            "outcome": None,
        }
        self._index += 1

    # ---------- sub-tasks (second routing level) ----------

    def begin_subtask(self, plan, spec: str) -> None:
        """Record a sub-task decision. An allowed one is written when its usage arrives; a refused one now."""
        self._flush_pending_without_usage()
        policy = self.estimator.policy
        rec = {
            "schema": SCHEMA_VERSION, "task_id": self.task_id, "config": self.config,
            "decision_index": self._index, "ts_utc": _now(), "level": "subtask",
            "engine": None,
            "policy": {"version": policy.version, "rule": plan.rule, "note": plan.note},
            "decision": {"from_tier": None, "to_tier": plan.tier, "model": policy.models[plan.tier].id,
                         "effort": plan.effort, "switched": False, "refused": not plan.allowed},
            "subtask": {"spec_tokens": plan.spec_tokens, "spec_excerpt": spec[:PROMPT_EXCERPT_CHARS],
                        "fresh_context": True, "cache": "reset (fresh context)", "floor_paths": plan.floor_paths},
            "estimate": {"stay_usd": 0.0, "switch_usd": 0.0, "cache_warm": False, "payback_calls": None,
                         "priced_target_tier": plan.tier},
            "usage": None, "estimate_check": None, "outcome": None,
        }
        self._index += 1
        if plan.allowed:
            self._pending = rec
        else:
            self._append(rec)

    # ---------- after the call ----------

    def complete_call(self, usage: Usage) -> None:
        """Attach the reported usage to the pending decision and write the record."""
        if self._pending is None:
            raise RuntimeError("complete_call() without a pending decision")
        rec = self._pending
        reported = self.estimator.reported_cost(usage.tier, usage.uncached_input_tokens,
                                                usage.cached_input_tokens, usage.output_tokens)
        # The estimate that applies to the tier that really answered:
        # staying is priced as stay_usd, a switch as switch_usd.
        estimated = rec["estimate"]["switch_usd"] if rec["decision"]["switched"] else rec["estimate"]["stay_usd"]
        rec["usage"] = {
            "tier": usage.tier,
            "model": self.estimator.policy.models[usage.tier].id,
            "uncached_input_tokens": usage.uncached_input_tokens,
            "cached_input_tokens": usage.cached_input_tokens,
            "output_tokens": usage.output_tokens,
            "latency_seconds": usage.latency_seconds,
            "reference_cost_usd": reported,
        }
        rec["estimate_check"] = {
            "estimated_usd": estimated,
            "reported_usd": reported,
            "ratio": (reported / estimated) if estimated else None,
        }
        self._append(rec)
        self._pending = None

    def _flush_pending_without_usage(self) -> None:
        if self._pending is not None:      # the call never finished (error, abort): keep the decision anyway
            self._append(self._pending)
            self._pending = None

    def _append(self, rec: Dict[str, Any]) -> None:
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(rec, sort_keys=True) + "\n")

    # ---------- end of task ----------

    def finalize(self, outcome: Dict[str, Any]) -> None:
        """Set the task's outcome on every record, rewriting the file atomically."""
        self._flush_pending_without_usage()
        records = read_trace(self.path)
        for rec in records:
            rec["outcome"] = outcome
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            for rec in records:
                handle.write(json.dumps(rec, sort_keys=True) + "\n")
        os.replace(tmp, self.path)


def read_trace(path: str) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]
