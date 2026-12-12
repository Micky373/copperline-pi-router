"""The policy's decision for the next call. Engines advise; this function decides.

Order of evaluation (every step names the rule it applies, from POLICY.md):

  1. Start   first call of a task: use the policy's start tier.
  2. U1, U2  a step-up signal from the run itself: go to (or stay on) the strong tier.
  3. E1, D1  otherwise take the engine's advice, but only if its confidence is high enough (E1).
             A move DOWN is allowed only after enough calm calls (D1).
  4. C1      once the task's reference cost passes the ceiling, steer to the cheap tier.
  5. N2, N1  hold a move that was not forced: not within N2 calls of the last switch, and a move
             down only if staying is not cheaper than switching (N1, priced by the estimator).
             Forced moves (Start, U1, U2, C1) skip this step.
  6. F1      LAST: apply the floors. A floor raises the tier if it is too low; nothing above this
             line, and nothing an engine says, can leave the tier below a floor.

L1 (latency target) is reported in the receipt (receipt.build_receipt), not enforced here.
No free text reaches this function: it takes numbers and the paths the agent touched, so text in a
task cannot lower a floor (see tests/test_decide.py, TaskTextCannotLowerAFloor).
"""
from typing import Optional, Tuple

from .estimator import CallProfile, Estimator
from .policy import Policy, PolicyError, tier_rank
from .types import Decision, EngineAdvice, SessionFeatures


def _triggered_step_up(policy: Policy, features: SessionFeatures) -> Optional[str]:
    for rule_id in sorted(policy.step_up):
        rule = policy.step_up[rule_id]
        if not hasattr(features, rule.signal):
            raise PolicyError("step-up rule %s uses unknown signal %r" % (rule_id, rule.signal))
        if getattr(features, rule.signal) >= rule.at_least:
            return rule_id
    return None


def decide(policy: Policy, estimator: Estimator, advice: EngineAdvice,
           features: SessionFeatures, profile: CallProfile, cost_so_far_usd: float) -> Decision:
    current = features.current_tier
    forced = False          # forced moves skip the N1/N2 holds
    note = ""

    # 1-3: what do we want?
    if features.call_index == 0:
        desired, rule, forced = policy.start_tier, "Start", True
        note = "first call of the task: start on the %s model" % desired
    else:
        up_rule = _triggered_step_up(policy, features)
        if up_rule is not None:
            desired, rule, forced = "strong", up_rule, True
            note = "the run shows trouble (%s): use the strong model" % policy.step_up[up_rule].signal
        elif advice.confidence < policy.engine_min_confidence:
            desired, rule = current, "E1"
            note = "engine advice ignored: confidence %.2f is below %.2f" % (
                advice.confidence, policy.engine_min_confidence)
        elif advice.tier == current:
            desired, rule = current, "E1"
            note = "engine agrees: stay on the %s model" % current
        elif tier_rank(advice.tier) < tier_rank(current):           # a move down
            if features.quiet_calls >= policy.d1_quiet_calls:
                desired, rule = advice.tier, "D1"
                note = "%d calm calls in a row: step down" % features.quiet_calls
            else:
                desired, rule = current, "D1"
                note = "step down held: only %d calm calls, need %d" % (
                    features.quiet_calls, policy.d1_quiet_calls)
        else:                                                      # a move up advised by the engine
            desired, rule = advice.tier, "E1"
            note = "engine advises the strong model (confidence %.2f)" % advice.confidence

    # 4: cost ceiling steers to the cheap tier
    if cost_so_far_usd >= policy.cost_ceiling_per_task_usd and desired != "cheap":
        desired, rule, forced = "cheap", "C1", True
        note = "task cost $%.2f reached the $%.2f ceiling: use the cheap model" % (
            cost_so_far_usd, policy.cost_ceiling_per_task_usd)

    considered = desired    # the move that gets priced and logged, even if step 5 then holds it

    # 5: hold moves that were not forced
    if desired != current and not forced:
        est = estimator.estimate(profile, desired)
        if features.calls_since_last_switch < policy.n2_calls:
            desired, rule = current, "N2"
            note = "switch held: only %d calls since the last switch, need %d" % (
                features.calls_since_last_switch, policy.n2_calls)
        elif tier_rank(desired) < tier_rank(current) and est.switch_usd > est.stay_usd * policy.n1_margin:
            desired, rule = current, "N1"
            note = "switch held: switching costs $%.4f, staying costs $%.4f for the next call" % (
                est.switch_usd, est.stay_usd)

    # 6: floors, last, so that nothing above can end up below one
    tier, floor_rule = policy.apply_floor(desired, features.touched_paths)
    if floor_rule is not None:
        rule = floor_rule
        note = "path floor %s: this work must run on the %s model" % (floor_rule, tier)

    effort = advice.effort
    if tier == "strong" and effort == "low":
        effort = "medium"

    # Log the estimate for the move actually made, or else for the move that was considered and held.
    priced = tier if tier != current else considered
    return Decision(tier=tier, effort=effort, rule=rule, switched=(tier != current),
                    estimate=estimator.estimate(profile, priced), note=note)
