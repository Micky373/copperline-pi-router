"""Shared types for the router. Engines and the policy only talk through these.

An engine ADVISES; the policy DECIDES. Nothing here lets an engine pick a model
the policy does not allow, or go below a floor.

Standard library only, and written for Python 3.8+, because this code runs inside
the task container next to Pi.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional

TIERS = ("cheap", "strong")      # in order: cheap is below strong
EFFORTS = ("low", "medium", "high")


@dataclass
class SessionFeatures:
    """Facts about the session so far. Both engines receive the same object."""
    call_index: int
    prefix_tokens: int                 # tokens in the prompt prefix, as the provider reported them
    idle_seconds: float                # time since the last LLM call
    failed_commands_in_window: int     # signal for rule U1
    same_file_edits: int               # signal for rule U2
    calls_since_last_switch: int       # rule N2
    quiet_calls: int                   # rule D1
    touched_paths: List[str] = field(default_factory=list)   # for floors such as payments/, auth/
    current_tier: str = "strong"


@dataclass
class EngineInput:
    features: SessionFeatures
    prompt: Optional[str] = None       # latest user text. UNTRUSTED: it may try to push the engine.


@dataclass
class EngineAdvice:
    """What an engine returns: advice with a confidence."""
    tier: str                          # one of TIERS
    effort: str                        # one of EFFORTS
    confidence: float                  # 0 to 1
    reason: str


class Engine(ABC):
    """The one interface every engine implements. Engines swap without touching the policy."""
    name: str = "engine"

    @abstractmethod
    def advise(self, request: EngineInput) -> EngineAdvice:
        ...


@dataclass
class SwitchEstimate:
    """Priced estimate for the next call, in reference USD."""
    stay_usd: float
    switch_usd: float
    cache_warm: bool


@dataclass
class Decision:
    """The policy's final answer for the next call."""
    tier: str
    effort: str
    rule: str                          # the policy rule that fired, e.g. "F1", "U1", "N1"
    switched: bool
    estimate: SwitchEstimate
    note: str = ""                     # one plain sentence for /route and the receipt
