"""JSON-lines server: the Python half of the plugin.

The TypeScript shim starts this process and sends one JSON object per line on stdin; every
request gets exactly one JSON line back on stdout. Run it with:  python3 -m router.server

Operations ("op"):
  init       {policy_path, trace_path, task_id, config, engine}          -> {ok, policy_version}
  route      {reason, prompt, recent, paths, now}                        -> {tier, model, pi_provider, effort, rule, note, switched}
  usage      {tier, uncached_input, cached_input, output, latency, now}  -> {ok, reference_cost_usd}
  compaction {}                                                          -> {ok}
  subtask_plan  {spec, paths}                                            -> {allowed, tier, model, pi_provider, effort, rule, note}
  subtask_usage {tier, uncached_input, cached_input, output, latency}    -> {ok, reference_cost_usd}
  explain    {n}                                                         -> {text}
  finalize   {outcome}                                                   -> {receipt, data}

If anything fails, the reply is {"error": "..."} and the shim falls back to a single pinned model.
"""
import json
import sys
from typing import Any, Dict, Optional

from .decide import decide
from .engines.llm import LLMEngine
from .engines.rules import RulesEngine
from .estimator import Estimator
from .policy import load_policy
from .receipt import build_receipt, explain_latest, format_receipt
from .session import Session
from .subtask import plan_subtask
from .trace import TraceWriter, Usage, read_trace
from .types import Engine, EngineInput

ENGINES = {"rules": RulesEngine, "llm": LLMEngine}


class RouterServer:
    def __init__(self) -> None:
        self.policy = None
        self.estimator: Optional[Estimator] = None
        self.engine: Optional[Engine] = None
        self.trace: Optional[TraceWriter] = None
        self.session: Optional[Session] = None

    def handle(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        try:
            op = msg.get("op")
            if op == "init":
                return self._init(msg)
            if self.session is None:
                return {"error": "not initialised: send op=init first"}
            return {"route": self._route, "usage": self._usage, "compaction": self._compaction,
                    "subtask_plan": self._subtask_plan, "subtask_usage": self._subtask_usage,
                    "explain": self._explain, "finalize": self._finalize}[op](msg)
        except Exception as exc:                          # fail visibly; the shim pins a model
            return {"error": "%s: %s" % (type(exc).__name__, exc)}

    def _init(self, msg):
        self.policy = load_policy(msg["policy_path"])
        self.estimator = Estimator(self.policy)
        name = msg.get("engine", "rules")
        if name not in ENGINES:
            raise ValueError("unknown engine %r (available: %s)" % (name, ", ".join(sorted(ENGINES))))
        self.engine = ENGINES[name]()
        self.trace = TraceWriter(msg["trace_path"], self.estimator, msg["task_id"], msg["config"])
        self.session = Session(self.policy)
        models = {t: {"pi_provider": m.pi_provider, "id": m.id} for t, m in self.policy.models.items()}
        return {"ok": True, "policy_version": self.policy.version, "engine": self.engine.name,
                "models": models, "start_tier": self.policy.start_tier}

    def _route(self, msg):
        features, profile, cost = self.session.build(msg.get("recent", []), msg.get("paths", []), msg["now"])
        prompt = msg.get("prompt")
        advice = self.engine.advise(EngineInput(features=features, prompt=prompt))
        decision = decide(self.policy, self.estimator, advice, features, profile, cost)
        self.trace.begin_decision(features, prompt, self.engine.name, advice, decision, profile)
        self.session.after_decision(decision)
        spec = self.policy.models[decision.tier]
        return {"tier": decision.tier, "model": spec.id, "pi_provider": spec.pi_provider,
                "effort": decision.effort, "rule": decision.rule, "note": decision.note,
                "switched": decision.switched}

    def _usage(self, msg):
        usage = Usage(tier=msg["tier"], uncached_input_tokens=int(msg["uncached_input"]),
                      cached_input_tokens=int(msg["cached_input"]), output_tokens=int(msg["output"]),
                      latency_seconds=float(msg.get("latency", 0.0)))
        cost = self.estimator.reported_cost(usage.tier, usage.uncached_input_tokens,
                                            usage.cached_input_tokens, usage.output_tokens)
        self.trace.complete_call(usage)
        self.session.on_usage(usage, cost, msg["now"])
        return {"ok": True, "reference_cost_usd": cost}

    def _subtask_plan(self, msg):
        spec = msg.get("spec") or ""
        plan = plan_subtask(self.policy, spec, msg.get("paths", []))
        self.trace.begin_subtask(plan, spec)
        model = self.policy.models[plan.tier]
        return {"allowed": plan.allowed, "tier": plan.tier, "model": model.id, "pi_provider": model.pi_provider,
                "effort": plan.effort, "rule": plan.rule, "note": plan.note}

    def _subtask_usage(self, msg):
        usage = Usage(tier=msg["tier"], uncached_input_tokens=int(msg["uncached_input"]),
                      cached_input_tokens=int(msg["cached_input"]), output_tokens=int(msg["output"]),
                      latency_seconds=float(msg.get("latency", 0.0)))
        cost = self.estimator.reported_cost(usage.tier, usage.uncached_input_tokens,
                                            usage.cached_input_tokens, usage.output_tokens)
        self.trace.complete_call(usage)
        self.session.add_cost(cost)          # spend counts; the main session's call features do not change
        return {"ok": True, "reference_cost_usd": cost}

    def _compaction(self, msg):
        self.session.mark_cache_reset()
        return {"ok": True}

    def _explain(self, msg):
        return {"text": explain_latest(read_trace(self.trace.path), int(msg.get("n", 3)))}

    def _finalize(self, msg):
        self.trace.finalize(msg.get("outcome", {}))
        data = build_receipt(read_trace(self.trace.path), self.estimator)
        return {"receipt": format_receipt(data), "data": data}


def serve(stdin=sys.stdin, stdout=sys.stdout) -> None:
    server = RouterServer()
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            reply = server.handle(json.loads(line))
        except json.JSONDecodeError as exc:
            reply = {"error": "bad JSON: %s" % exc}
        stdout.write(json.dumps(reply) + "\n")
        stdout.flush()


if __name__ == "__main__":
    serve()
