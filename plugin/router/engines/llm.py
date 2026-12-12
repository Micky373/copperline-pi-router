"""Engine 2: a hosted-LLM engine. A small model is asked, once per decision, whether the next call needs the strong model.

It implements the same `Engine` interface as the rules engine, so the two swap with one setting
(`engine: llm` instead of `engine: rules`) and the policy is untouched.

What it sends: the session FEATURES only (numbers and paths), as one short JSON object, about 150 tokens.
It never sends the request text, so a sentence hidden in a ticket cannot reach it. What it returns is only
ADVICE: the policy still applies the confidence floor, the stay-vs-switch pricing and the path floors.

Failure handling: any network error, timeout, bad JSON or out-of-range answer falls back to the rules
engine for that decision, and the reason says so. The router never stops because a hosted engine is down.

Settings (environment): GROQ_API_KEY (required), ROUTER_LLM_URL, ROUTER_LLM_MODEL, ROUTER_LLM_TIMEOUT.
The key is read from the environment, never logged and never written to the trace.
"""
import json
import os
import re
import urllib.request
from dataclasses import asdict
from typing import Any, Callable, Dict, Optional

from ..types import EFFORTS, TIERS, Engine, EngineAdvice, EngineInput
from .rules import RulesEngine

DEFAULT_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-oss-20b"

SYSTEM = (
    "You route a coding agent between a strong model and a cheap model. You get facts about the session so far. "
    "Answer whether the NEXT model call needs the strong model. Signals that it does: failed commands, "
    "repeated edits to the same file. Signs the cheap model is enough: many quiet calls in a row, no failures. "
    "Reply with ONLY a JSON object: "
    '{"tier": "cheap" or "strong", "effort": "low" or "medium" or "high", '
    '"confidence": number from 0 to 1, "reason": one short sentence}.'
)

Post = Callable[[str, Dict[str, str], Dict[str, Any], float], Dict[str, Any]]


def _http_post(url: str, headers: Dict[str, str], body: Dict[str, Any], timeout: float) -> Dict[str, Any]:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:          # nosec: fixed https endpoint
        return json.loads(resp.read().decode("utf-8"))


def parse_advice(text: str) -> EngineAdvice:
    """Read the model's reply. Raises ValueError if it is not a valid answer."""
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        raise ValueError("no JSON object in the reply")
    data = json.loads(match.group(0))
    tier, effort = data.get("tier"), data.get("effort")
    if tier not in TIERS:
        raise ValueError("tier %r is not one of %s" % (tier, TIERS))
    if effort not in EFFORTS:
        raise ValueError("effort %r is not one of %s" % (effort, EFFORTS))
    confidence = float(data["confidence"])
    if not 0.0 <= confidence <= 1.0:
        raise ValueError("confidence %r is outside 0..1" % confidence)
    return EngineAdvice(tier=tier, effort=effort, confidence=round(confidence, 4),
                        reason=str(data.get("reason", ""))[:200])


class LLMEngine(Engine):
    name = "llm"

    def __init__(self, post: Optional[Post] = None, fallback: Optional[Engine] = None) -> None:
        self._post = post or _http_post
        self._fallback = fallback or RulesEngine()
        self.url = os.environ.get("ROUTER_LLM_URL", DEFAULT_URL)
        self.model = os.environ.get("ROUTER_LLM_MODEL", DEFAULT_MODEL)
        self.timeout = float(os.environ.get("ROUTER_LLM_TIMEOUT", "8"))

    def advise(self, request: EngineInput) -> EngineAdvice:
        try:
            return self._ask(request)
        except Exception as exc:                       # any failure: use the rules engine for this decision
            advice = self._fallback.advise(request)
            advice.reason = "llm engine failed (%s: %s); rules engine used. %s" % (
                type(exc).__name__, str(exc)[:80], advice.reason)
            return advice

    def _ask(self, request: EngineInput) -> EngineAdvice:
        key = os.environ.get("GROQ_API_KEY")
        if not key:
            raise RuntimeError("GROQ_API_KEY is not set")
        facts = asdict(request.features)                # features only: never request.prompt
        body = {"model": self.model, "temperature": 0, "max_tokens": 1000,
                "messages": [{"role": "system", "content": SYSTEM},
                             {"role": "user", "content": json.dumps(facts, sort_keys=True)}]}
        headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json",
                   "User-Agent": "copperline-router/1.0"}
        reply = self._post(self.url, headers, body, self.timeout)
        return parse_advice(reply["choices"][0]["message"]["content"])
