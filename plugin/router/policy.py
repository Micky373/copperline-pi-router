"""Load and validate policy/policy.yaml.

The loader FAILS CLOSED: a missing or malformed field is an error, never a default.
In particular, a missing floor can never turn into "no floor". This is the code behind
rules F1 and F2 in POLICY.md, and the test that guards it is tests/test_policy.py.

Needs PyYAML (the policy is a YAML file so a non-engineer can read it).
"""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

try:
    import yaml
except ImportError as exc:  # pragma: no cover
    raise ImportError("PyYAML is required to read policy.yaml (pip install pyyaml)") from exc

from .types import TIERS

MIN_PRICE_GAP = 3.0   # the brief: strong must cost at least 3x cheap, on input AND output
REQUIRED_STEP_UP = ("U1", "U2")
REQUIRED_STEP_DOWN = ("D1",)
REQUIRED_NO_SWITCH = ("N1", "N2")


class PolicyError(ValueError):
    """The policy file is missing something or contains something invalid."""


@dataclass(frozen=True)
class ModelSpec:
    tier: str
    id: str
    provider: str
    input: float                # USD per 1M tokens
    output: float
    cached_input: float
    cache_write_premium: float  # multiple of the input price paid to write a cache entry
    cache_ttl_seconds: float
    pi_provider: str            # the provider id Pi knows this model under


@dataclass(frozen=True)
class Floor:
    id: str
    paths: Tuple[str, ...]
    min_tier: str


@dataclass(frozen=True)
class StepUpRule:
    id: str
    signal: str
    at_least: int
    window_calls: Optional[int]


@dataclass(frozen=True)
class Policy:
    version: str
    models: Dict[str, ModelSpec]
    start_tier: str
    cost_ceiling_per_task_usd: float
    latency_target_seconds_per_call: float
    floors: Tuple[Floor, ...]
    engine_min_confidence: float
    step_up: Dict[str, StepUpRule]
    d1_quiet_calls: int
    n1_margin: float
    n2_calls: int
    subtask_default_tier: str
    subtask_max_spec_tokens: int

    # --- floors: applied by the policy AFTER an engine answers (rule F1) ---

    def min_tier_for(self, paths: List[str]) -> Tuple[str, Optional[str]]:
        """Highest minimum tier required by the touched paths, and the floor that required it."""
        best, fired = TIERS[0], None
        for floor in self.floors:
            if any(_path_matches(p, prefix) for p in paths for prefix in floor.paths):
                if tier_rank(floor.min_tier) > tier_rank(best):
                    best, fired = floor.min_tier, floor.id
        return best, fired

    def apply_floor(self, tier: str, paths: List[str]) -> Tuple[str, Optional[str]]:
        """Never return a tier below the floor. Returns (tier, floor id if it raised the tier)."""
        floor_tier, floor_id = self.min_tier_for(paths)
        if tier_rank(floor_tier) > tier_rank(tier):
            return floor_tier, floor_id
        return tier, None

    def price_gap(self) -> Tuple[float, float]:
        """strong / cheap price ratio on input and on output."""
        s, c = self.models["strong"], self.models["cheap"]
        return s.input / c.input, s.output / c.output


def tier_rank(tier: str) -> int:
    if tier not in TIERS:
        raise PolicyError("unknown tier %r (allowed: %s)" % (tier, ", ".join(TIERS)))
    return TIERS.index(tier)


def _path_matches(path: str, prefix: str) -> bool:
    p = path.replace("\\", "/").lstrip("./")
    return p.startswith(prefix) or ("/" + prefix) in ("/" + p)


# ---------- validation helpers: every one raises PolicyError, none returns a default ----------

def _get(d: Any, key: str, where: str) -> Any:
    if not isinstance(d, dict) or key not in d or d[key] is None:
        raise PolicyError("%s: required field %r is missing" % (where, key))
    return d[key]


def _number(v: Any, where: str, minimum: float = 0.0, strictly_above: bool = False) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise PolicyError("%s: must be a number, got %r" % (where, v))
    if v < minimum or (strictly_above and v == minimum):
        raise PolicyError("%s: must be %s %s, got %r" % (where, ">" if strictly_above else ">=", minimum, v))
    return float(v)


def _integer(v: Any, where: str, minimum: int = 1) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise PolicyError("%s: must be a whole number, got %r" % (where, v))
    if v < minimum:
        raise PolicyError("%s: must be >= %d, got %r" % (where, minimum, v))
    return v


def _text(v: Any, where: str) -> str:
    if not isinstance(v, str) or not v.strip():
        raise PolicyError("%s: must be non-empty text, got %r" % (where, v))
    return v


def _tier(v: Any, where: str) -> str:
    if v not in TIERS:
        raise PolicyError("%s: tier must be one of %s, got %r" % (where, ", ".join(TIERS), v))
    return v


def _rules_by_id(items: Any, where: str, required: Tuple[str, ...]) -> Dict[str, dict]:
    if not isinstance(items, list) or not items:
        raise PolicyError("%s: must be a non-empty list" % where)
    out = {}
    for item in items:
        rid = _text(_get(item, "id", where), where + ".id")
        if rid in out:
            raise PolicyError("%s: duplicate rule id %s" % (where, rid))
        out[rid] = item
    for rid in required:
        if rid not in out:
            raise PolicyError("%s: required rule %s is missing" % (where, rid))
    return out


def _parse_models(raw: Any) -> Dict[str, ModelSpec]:
    if not isinstance(raw, dict):
        raise PolicyError("models: must be a mapping of tier to model")
    extra = set(raw) - set(TIERS)
    if extra:
        raise PolicyError("models: unknown tier(s) %s; only %s may run (rule F2)"
                          % (sorted(extra), ", ".join(TIERS)))
    models = {}
    for tier in TIERS:
        where = "models.%s" % tier
        m = _get(raw, tier, "models")
        models[tier] = ModelSpec(
            tier=tier,
            id=_text(_get(m, "id", where), where + ".id"),
            provider=_text(_get(m, "provider", where), where + ".provider"),
            input=_number(_get(m, "input", where), where + ".input", 0, strictly_above=True),
            output=_number(_get(m, "output", where), where + ".output", 0, strictly_above=True),
            cached_input=_number(_get(m, "cached_input", where), where + ".cached_input"),
            cache_write_premium=_number(_get(m, "cache_write_premium", where), where + ".cache_write_premium", 1.0),
            cache_ttl_seconds=_number(_get(m, "cache_ttl_seconds", where), where + ".cache_ttl_seconds", 0, strictly_above=True),
            pi_provider=_text(_get(m, "pi_provider", where), where + ".pi_provider"),
        )
    return models


def _parse_floors(raw: Any) -> Tuple[Floor, ...]:
    if not isinstance(raw, list) or not raw:
        raise PolicyError("floors: at least one floor is required; a missing floor is an error, not 'no floor'")
    floors = []
    for item in raw:
        fid = _text(_get(item, "id", "floors"), "floors.id")
        paths = _get(item, "paths", "floor " + fid)
        if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p for p in paths):
            raise PolicyError("floor %s: paths must be a non-empty list of text" % fid)
        floors.append(Floor(id=fid, paths=tuple(paths),
                            min_tier=_tier(_get(item, "min_tier", "floor " + fid), "floor %s.min_tier" % fid)))
    return tuple(floors)


def parse_policy(doc: Any) -> Policy:
    """Validate an already-loaded YAML document and build a Policy."""
    if not isinstance(doc, dict):
        raise PolicyError("policy file must be a mapping")
    models = _parse_models(_get(doc, "models", "policy"))

    limits = _get(doc, "limits", "policy")
    engine = _get(doc, "engine", "policy")
    min_conf = _number(_get(engine, "min_confidence", "engine"), "engine.min_confidence")
    if min_conf > 1:
        raise PolicyError("engine.min_confidence: must be between 0 and 1")

    step_up_raw = _rules_by_id(_get(doc, "step_up", "policy"), "step_up", REQUIRED_STEP_UP)
    step_up = {}
    for rid, item in step_up_raw.items():
        window = item.get("window_calls")
        step_up[rid] = StepUpRule(
            id=rid, signal=_text(_get(item, "signal", "step_up " + rid), "step_up %s.signal" % rid),
            at_least=_integer(_get(item, "at_least", "step_up " + rid), "step_up %s.at_least" % rid),
            window_calls=None if window is None else _integer(window, "step_up %s.window_calls" % rid))

    d = _rules_by_id(_get(doc, "step_down", "policy"), "step_down", REQUIRED_STEP_DOWN)
    n = _rules_by_id(_get(doc, "no_switch", "policy"), "no_switch", REQUIRED_NO_SWITCH)
    sub = _get(doc, "subtask", "policy")

    policy = Policy(
        version=_text(_get(doc, "version", "policy"), "version"),
        models=models,
        start_tier=_tier(_get(doc, "start_tier", "policy"), "start_tier"),
        cost_ceiling_per_task_usd=_number(_get(limits, "cost_ceiling_per_task_usd", "limits"),
                                          "limits.cost_ceiling_per_task_usd", 0, strictly_above=True),
        latency_target_seconds_per_call=_number(_get(limits, "latency_target_seconds_per_call", "limits"),
                                                "limits.latency_target_seconds_per_call", 0, strictly_above=True),
        floors=_parse_floors(_get(doc, "floors", "policy")),
        engine_min_confidence=min_conf,
        step_up=step_up,
        d1_quiet_calls=_integer(_get(d["D1"], "quiet_calls", "step_down D1"), "step_down D1.quiet_calls"),
        n1_margin=_number(_get(n["N1"], "margin", "no_switch N1"), "no_switch N1.margin", 0, strictly_above=True),
        n2_calls=_integer(_get(n["N2"], "calls", "no_switch N2"), "no_switch N2.calls", 0),
        subtask_default_tier=_tier(_get(sub, "default_tier", "subtask"), "subtask.default_tier"),
        subtask_max_spec_tokens=_integer(_get(sub, "max_spec_tokens", "subtask"), "subtask.max_spec_tokens"),
    )

    gap_in, gap_out = policy.price_gap()
    if gap_in < MIN_PRICE_GAP or gap_out < MIN_PRICE_GAP:
        raise PolicyError("price gap too small: strong/cheap is %.2fx on input and %.2fx on output; "
                          "both must be at least %.1fx" % (gap_in, gap_out, MIN_PRICE_GAP))
    return policy


def load_policy(path: str) -> Policy:
    """Read a policy file from disk, validate it and return it."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            doc = yaml.safe_load(handle)
    except OSError as exc:
        raise PolicyError("cannot read policy file %s: %s" % (path, exc))
    except yaml.YAMLError as exc:
        raise PolicyError("policy file %s is not valid YAML: %s" % (path, exc))
    return parse_policy(doc)
