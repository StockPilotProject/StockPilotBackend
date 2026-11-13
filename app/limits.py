"""
Per-request resource limits for the agent/graph entry points.

Centralised so /api/chat, /api/research and /api/answer apply the same bounds
on client-controlled inputs (ticker lists, free-text message/context) and the
same per-request tool-call budget inside both the LangGraph loop and the
hand-rolled research/answer loops.

Why these numbers:

* MAX_TICKERS_PER_REQUEST = 10 mirrors the existing bound the author added in
  app/tools/options_board.py for the same amplification concern ("a full
  portfolio can be dozens of holdings; each ticker is several sequential ...
  calls, so an uncapped request risks a multi-minute response / request
  timeout"). A full portfolio evaluation is capped at the same ceiling.
* MAX_TOOL_CALLS_PER_REQUEST = 32 is a loose per-request fan-out budget
  (roughly MAX_TICKERS_PER_REQUEST tickers * ~3 required tools in the context
  prompt). The LLM may still request more tool calls per turn, but excess
  calls are dropped rather than executed.
* TICKER_PATTERN matches the yfinance-compatible symbol shape used elsewhere
  in the codebase (uppercase letters plus '.' / '-', up to 6 chars).
"""
from __future__ import annotations

import re
from typing import Optional

# Request body limits
MAX_TICKERS_PER_REQUEST = 10
MAX_CONTEXT_LENGTH = 8_000      # free-text "context" / "message" from the client
MAX_HISTORY_ITEMS = 20          # conversation history turns kept
MAX_HISTORY_TEXT_LENGTH = 4_000 # per history item

# Per-request agent tool-call budget (counted across hops, not per hop).
MAX_TOOL_CALLS_PER_REQUEST = 32

TICKER_PATTERN = r"^[A-Z.\-]{1,6}$"
_TICKER_RE = re.compile(TICKER_PATTERN)


def normalize_tickers(raw: list[str] | None) -> list[str]:
    """Upper-case, strip, validate format, de-duplicate while preserving order,
    then clip to MAX_TICKERS_PER_REQUEST. Invalid-format entries are dropped
    silently (consistent with the market-data tool, which also validates).
    """
    if not raw:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for t in raw:
        if not isinstance(t, str):
            continue
        norm = t.strip().upper()
        if not norm or norm in seen or not _TICKER_RE.match(norm):
            continue
        seen.add(norm)
        out.append(norm)
        if len(out) >= MAX_TICKERS_PER_REQUEST:
            break
    return out
