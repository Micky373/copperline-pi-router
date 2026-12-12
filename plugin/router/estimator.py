"""Price the next LLM call if we STAY on the current model and if we SWITCH.

Every number here follows from the policy file (prices, cache lifetime) and from the
prefix size the provider last reported. The estimate is logged before the call; after the
call the provider's reported usage is logged next to it (see reported_cost), so the two can
be compared in traces/.

Cost of one call, in USD, with prices per 1M tokens:
    warm cache:  prefix * cached_input  +  new * input  +  output_tokens * output
    cold cache:  (prefix + new) * input * cache_write_premium  +  output_tokens * output

A new model cannot read the old model's cache, so a switch is always priced COLD for the
target model. Staying is priced warm only if the last call was recent (idle time under the
model's cache lifetime) and no compaction or sub-task start has reset the cache.

Known simplifications, stated so they can be checked (also in DESIGN.md / KNOWN_GAPS.md):
  * Expected output tokens are the same for both models.
  * The cache lifetime comes from the policy and is an unverified assumption.
  * Whether changing only reasoning effort keeps the cache is NOT modelled here.
"""
from dataclasses import dataclass
from typing import Optional

from .policy import Policy
from .types import SwitchEstimate

# The same text counts as fewer tokens on the cheap model's provider than on the strong model's.
# Measured on 2026-12-12 with one identical prompt: strong 52,316 tokens, cheap 47,337 tokens
# (evidence/pool_probe_results.json). Used only to convert a prefix size between the two.
CHEAP_TOKENS_PER_STRONG_TOKEN = 47337.0 / 52316.0

PER_MILLION = 1_000_000.0


@dataclass
class CallProfile:
    """What we know just before the next call."""
    prefix_tokens: int            # prompt size of the last call, as reported by the current model's provider
    new_tokens: int               # tokens added since that call (tool results, the user's reply)
    expected_output_tokens: int   # includes thinking tokens, which providers bill as output
    idle_seconds: float           # time since the last call
    current_tier: str
    cache_reset: bool = False     # a compaction or a sub-task start just emptied the cache


def convert_tokens(tokens: float, source_tier: str, target_tier: str) -> float:
    """Express a token count in the target model's tokenizer."""
    if source_tier == target_tier:
        return float(tokens)
    if source_tier == "strong":
        return tokens * CHEAP_TOKENS_PER_STRONG_TOKEN
    return tokens / CHEAP_TOKENS_PER_STRONG_TOKEN


class Estimator:
    def __init__(self, policy: Policy):
        self.policy = policy

    # ---------- building blocks ----------

    def cache_is_warm(self, profile: CallProfile) -> bool:
        ttl = self.policy.models[profile.current_tier].cache_ttl_seconds
        return (not profile.cache_reset) and profile.idle_seconds < ttl

    def call_cost(self, tier: str, prefix_tokens: float, new_tokens: float,
                  output_tokens: float, warm: bool) -> float:
        m = self.policy.models[tier]
        if warm:
            input_side = prefix_tokens * m.cached_input + new_tokens * m.input
        else:
            input_side = (prefix_tokens + new_tokens) * m.input * m.cache_write_premium
        return (input_side + output_tokens * m.output) / PER_MILLION

    # ---------- the decision-time estimate ----------

    def estimate(self, profile: CallProfile, target_tier: str) -> SwitchEstimate:
        """Cost of the next call if we stay, and if we switch to target_tier."""
        warm = self.cache_is_warm(profile)
        stay = self.call_cost(profile.current_tier, profile.prefix_tokens, profile.new_tokens,
                              profile.expected_output_tokens, warm)
        if target_tier == profile.current_tier:
            return SwitchEstimate(stay_usd=stay, switch_usd=stay, cache_warm=warm)
        prefix = convert_tokens(profile.prefix_tokens, profile.current_tier, target_tier)
        new = convert_tokens(profile.new_tokens, profile.current_tier, target_tier)
        switch = self.call_cost(target_tier, prefix, new, profile.expected_output_tokens, warm=False)
        return SwitchEstimate(stay_usd=stay, switch_usd=switch, cache_warm=warm)

    def payback_calls(self, profile: CallProfile, target_tier: str) -> Optional[float]:
        """After how many calls does the switch pay for itself?

        0.0  -> the switch is not dearer even on the first call.
        None -> it never pays (the target is not cheaper per call once its cache is warm).
        """
        est = self.estimate(profile, target_tier)
        extra_now = est.switch_usd - est.stay_usd
        if extra_now <= 0:
            return 0.0
        warm_stay = self.call_cost(profile.current_tier, profile.prefix_tokens, profile.new_tokens,
                                   profile.expected_output_tokens, warm=True)
        prefix = convert_tokens(profile.prefix_tokens, profile.current_tier, target_tier)
        new = convert_tokens(profile.new_tokens, profile.current_tier, target_tier)
        warm_switch = self.call_cost(target_tier, prefix, new, profile.expected_output_tokens, warm=True)
        saving_per_call = warm_stay - warm_switch
        if saving_per_call <= 0:
            return None
        return extra_now / saving_per_call

    # ---------- after the call: the same arithmetic on what the provider reported ----------

    def reported_cost(self, tier: str, uncached_input_tokens: int, cached_input_tokens: int,
                      output_tokens: int, cache_write_tokens: int = 0) -> float:
        """Reference cost of a finished call from the usage the provider reported.

        cache_write_tokens are the uncached input tokens that were written to a cache and
        carry the write premium; the rest of the uncached input is billed at the plain price.
        """
        m = self.policy.models[tier]
        plain = max(uncached_input_tokens - cache_write_tokens, 0)
        cost = (plain * m.input
                + cache_write_tokens * m.input * m.cache_write_premium
                + cached_input_tokens * m.cached_input
                + output_tokens * m.output)
        return cost / PER_MILLION
