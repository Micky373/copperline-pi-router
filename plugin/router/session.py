"""Session state: turns raw facts from Pi into the features the engine and policy use.

The TypeScript shim sends only raw facts (tool results, touched paths, reported usage,
timestamps). All counting happens here, in Python, so it can be tested.

Definitions (these are what POLICY.md rules U1, U2 and D1 count):
  failed command    a `bash` tool result with isError true
  same-file edits   the highest number of successful `edit` or `write` results on one path
  troubled call     a call whose new tool results include a failed command or an edit to a
                    file that was already edited; any other call is a quiet call
  window            U1 counts failed commands over the last `window_calls` calls (from the policy)
"""
from collections import deque
from typing import Deque, Dict, List, Optional, Set, Tuple

from .estimator import CallProfile
from .policy import Policy
from .trace import Usage
from .types import Decision, SessionFeatures

COMMAND_TOOLS = {"bash"}
EDIT_TOOLS = {"edit", "write"}
NEVER_SWITCHED = 10_000          # "calls since last switch" before any switch: N2 must not block the start
DEFAULT_OUTPUT_TOKENS = 300      # expected output size before any call has been seen


class Session:
    def __init__(self, policy: Policy):
        self.policy = policy
        u1 = policy.step_up["U1"]
        self.window_calls = u1.window_calls or 5
        self.current_tier = policy.start_tier       # the tier that answered the last call
        self.calls = 0                              # route() calls so far
        self.calls_since_switch = NEVER_SWITCHED
        self.quiet_calls = 0
        self.fail_window: Deque[int] = deque(maxlen=self.window_calls)
        self.edit_counts: Dict[str, int] = {}
        self.touched: Set[str] = set()
        self.cache_reset = False                    # set by a compaction or a sub-task start
        self.cost_usd = 0.0
        # from the last finished call:
        self.last_total_input = 0
        self.last_output = 0
        self.growth = 0
        self.last_ts: Optional[float] = None
        self.outputs: List[int] = []

    # ---------- before a call ----------

    def build(self, recent_results: List[dict], paths: List[str],
              now: float) -> Tuple[SessionFeatures, CallProfile, float]:
        """Fold the new tool results in, then describe the session for the engine and the policy."""
        new_failures = sum(1 for r in recent_results if r.get("tool") in COMMAND_TOOLS and r.get("is_error"))
        repeated_edit = False
        for r in recent_results:
            path = r.get("path")
            if path and r.get("tool") in EDIT_TOOLS and not r.get("is_error"):
                self.edit_counts[path] = self.edit_counts.get(path, 0) + 1
                repeated_edit = repeated_edit or self.edit_counts[path] > 1
        self.touched.update(p for p in paths if p)
        self.touched.update(r["path"] for r in recent_results if r.get("path"))

        if self.calls > 0:
            self.fail_window.append(new_failures)
            troubled = new_failures > 0 or repeated_edit
            self.quiet_calls = 0 if troubled else self.quiet_calls + 1

        idle = 0.0 if self.last_ts is None else max(0.0, now - self.last_ts)
        expected_out = int(sum(self.outputs) / len(self.outputs)) if self.outputs else DEFAULT_OUTPUT_TOKENS
        prefix = self.last_total_input + self.last_output

        features = SessionFeatures(
            call_index=self.calls,
            prefix_tokens=prefix,
            idle_seconds=idle,
            failed_commands_in_window=sum(self.fail_window),
            same_file_edits=max(self.edit_counts.values()) if self.edit_counts else 0,
            calls_since_last_switch=self.calls_since_switch,
            quiet_calls=self.quiet_calls,
            touched_paths=sorted(self.touched),
            current_tier=self.current_tier,
        )
        profile = CallProfile(
            prefix_tokens=prefix, new_tokens=max(self.growth - self.last_output, 0),
            expected_output_tokens=expected_out, idle_seconds=idle,
            current_tier=self.current_tier, cache_reset=self.cache_reset)
        return features, profile, self.cost_usd

    def after_decision(self, decision: Decision) -> None:
        self.calls += 1
        self.calls_since_switch = 0 if decision.switched else (
            self.calls_since_switch + 1 if self.calls_since_switch < NEVER_SWITCHED else self.calls_since_switch)
        self.cache_reset = False      # the reset has been priced into this decision

    # ---------- after a call ----------

    def on_usage(self, usage: Usage, reference_cost_usd: float, now: float) -> None:
        total = usage.uncached_input_tokens + usage.cached_input_tokens
        self.growth = max(total - self.last_total_input, 0) if self.last_total_input else 0
        self.last_total_input = total
        self.last_output = usage.output_tokens
        self.outputs.append(usage.output_tokens)
        self.current_tier = usage.tier
        self.cost_usd += reference_cost_usd
        self.last_ts = now

    def add_cost(self, reference_cost_usd: float) -> None:
        """A sub-task's cost counts toward the session's spend but does not change its call features."""
        self.cost_usd += reference_cost_usd

    def mark_cache_reset(self) -> None:
        """A compaction (or the start of a sub-task) emptied the provider's cache."""
        self.cache_reset = True
