"""
Strict validation for analyst-sourced strategy payloads before persisting
them to the shared strategies table.

The ingest LLM is fed untrusted third-party transcript text, so the
structure of its output is untrusted. We validate here instead of relying
only on DB check constraints so that names colliding with built-in
patterns are refused, enum fields are gated against a server-side
allow-list, and free-text fields are length-capped.
"""
from __future__ import annotations

from app.tools.candle_patterns import _KNOWN_PATTERNS

# Reserved namespace: strategy names that match built-in candlestick
# patterns are refused on the write path. Resolve from candle_patterns so
# the two cannot drift.
_BUILTIN_PATTERN_NAMES = frozenset(_KNOWN_PATTERNS)

_SIGNAL_VALUES = frozenset({"bullish", "bearish", "neutral"})
_PATTERN_TYPE_VALUES = frozenset({"reversal", "continuation", "indecision"})
_STANCE_HINT_VALUES = frozenset({"consider_buy", "consider_sell", "hold", "watch"})
_RELIABILITY_VALUES = frozenset({"low", "medium", "high"})

_NAME_MAX_LEN = 120
_DESCRIPTION_MAX_LEN = 2000


def is_builtin_pattern_name(name: str) -> bool:
    if not isinstance(name, str):
        return False
    return name.strip() in _BUILTIN_PATTERN_NAMES


def validate_analyst_strategy(strategy: dict) -> dict:
    if not isinstance(strategy, dict):
        raise ValueError("strategy must be an object")

    name = strategy.get("name")
    if not isinstance(name, str):
        raise ValueError("name must be a string")
    name = name.strip()
    if not name:
        raise ValueError("name is required")
    if len(name) > _NAME_MAX_LEN:
        raise ValueError("name exceeds max length")
    if name in _BUILTIN_PATTERN_NAMES:
        raise ValueError("name collides with a built-in pattern")

    description = strategy.get("description", "")
    if not isinstance(description, str):
        raise ValueError("description must be a string")
    if len(description) > _DESCRIPTION_MAX_LEN:
        raise ValueError("description exceeds max length")

    signal = strategy.get("signal", "neutral")
    if signal not in _SIGNAL_VALUES:
        raise ValueError("signal not in allow-list")

    pattern_type = strategy.get("pattern_type", "reversal")
    if pattern_type not in _PATTERN_TYPE_VALUES:
        raise ValueError("pattern_type not in allow-list")

    stance_hint = strategy.get("stance_hint", "watch")
    if stance_hint not in _STANCE_HINT_VALUES:
        raise ValueError("stance_hint not in allow-list")

    reliability = strategy.get("reliability", "medium")
    if reliability not in _RELIABILITY_VALUES:
        raise ValueError("reliability not in allow-list")

    return {
        "name": name,
        "description": description,
        "signal": signal,
        "pattern_type": pattern_type,
        "stance_hint": stance_hint,
        "reliability": reliability,
    }
