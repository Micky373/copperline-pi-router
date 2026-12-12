"""The second routing level: choosing a model for a sub-task.

The main agent can hand a self-contained piece of work to a sub-task by writing a SPEC. The sub-task runs
in a fresh context (just the spec, no history), so nothing it needs is in any provider's cache: a
sub-task start is a cache reset and is priced cold. Which model runs it is decided here, in Python,
from the policy only. Rules, in order:

  S2  the spec is longer than subtask.max_spec_tokens        -> refused (the agent must write a shorter spec)
  S1  otherwise start from subtask.default_tier
  F1  a floor path named in the spec raises the tier to the floor's minimum (same floors as the main level)
"""
import re
from dataclasses import dataclass
from typing import List

from .policy import Policy

CHARS_PER_TOKEN = 4                        # rough: English and code average about four characters a token
PATH_LIKE = re.compile(r"[\w.\-]+(?:/[\w.\-]+)+/?")
EFFORT = {"cheap": "low", "strong": "medium"}


@dataclass(frozen=True)
class SubtaskPlan:
    allowed: bool
    tier: str
    effort: str
    rule: str
    note: str
    spec_tokens: int
    floor_paths: List[str]


def estimate_spec_tokens(spec: str) -> int:
    return max(1, (len(spec) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN)


def paths_named_in(spec: str, extra_paths: List[str]) -> List[str]:
    """Paths the spec mentions, plus any the caller names explicitly."""
    found = [m.group(0) for m in PATH_LIKE.finditer(spec)]
    return list(dict.fromkeys(found + list(extra_paths)))


def plan_subtask(policy: Policy, spec: str, extra_paths: List[str] = ()) -> SubtaskPlan:
    tokens = estimate_spec_tokens(spec)
    tier = policy.subtask_default_tier
    if tokens > policy.subtask_max_spec_tokens:
        return SubtaskPlan(False, tier, EFFORT[tier], "S2",
                           "spec is about %d tokens; the limit is %d. Write a shorter, self-contained spec."
                           % (tokens, policy.subtask_max_spec_tokens), tokens, [])
    paths = paths_named_in(spec, list(extra_paths))
    raised, floor_id = policy.apply_floor(tier, paths)
    if floor_id is not None:
        hit = [p for p in paths if policy.min_tier_for([p])[1] == floor_id]
        return SubtaskPlan(True, raised, EFFORT[raised], "F1",
                           "floor %s: the spec names %s, which needs at least the %s model"
                           % (floor_id, ", ".join(hit), raised), tokens, hit)
    return SubtaskPlan(True, tier, EFFORT[tier], "S1",
                       "sub-task starts on the %s model by policy (fresh context, priced cold)" % tier, tokens, [])
