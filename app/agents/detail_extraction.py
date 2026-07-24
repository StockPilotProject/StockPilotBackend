"""
Shared parsing of raw tool-output text into the structured `detail` dict rendered by
AnalysisCard (both the evaluate flow and the research flow):
{ metrics, analyst_ratings, volatility, patterns, analyst_facts, news }.

Split out of synthesis.py so research_agent.py can reuse the same parsers instead of
duplicating them.
"""
import json
import re

_SUMMARY_MAX = 400


def _parse_market_data(text: str) -> dict | None:
    """Extract key metrics from get_market_data output text."""
    # Format: "NVDA (NVIDIA Corporation): price $194.83, P/E 45.2, 52w $47.0-$153.1, market cap $4.8T"
    m_price = re.search(r"price \$([0-9.]+)", text)
    m_pe = re.search(r"P/E ([0-9.]+)", text)
    m_52w = re.search(r"52w \$([0-9.]+)-\$([0-9.]+)", text)
    m_cap = re.search(r"market cap (\$[0-9.]+[TBMK])", text)
    m_name = re.search(r"\(([^)]+)\)", text)
    if not m_price:
        return None
    return {
        "price": m_price.group(1),
        "pe": m_pe.group(1) if m_pe else None,
        "week52_low": m_52w.group(1) if m_52w else None,
        "week52_high": m_52w.group(2) if m_52w else None,
        "market_cap": m_cap.group(1) if m_cap else None,
        "name": m_name.group(1) if m_name else None,
    }


def _parse_volatility(text: str) -> dict | None:
    """Extract VIX regime + next-earnings timing — kept separate from `metrics`, not
    "fundamentals": this is the volatility-event lens (docs/trades-architecture.md §1a),
    surfaced as its own highlighted section rather than buried in a metrics grid."""
    m_earnings = re.search(r"Next earnings: (\d{4}-\d{2}-\d{2})(?: \((-?\d+)d\))?", text)
    m_vix = re.search(r"VIX ([0-9.]+) \((\w+)\)", text)
    if not m_earnings and not m_vix:
        return None
    return {
        "next_earnings_date": m_earnings.group(1) if m_earnings else None,
        "days_to_earnings": m_earnings.group(2) if m_earnings and m_earnings.group(2) else None,
        "vix": m_vix.group(1) if m_vix else None,
        "vix_regime": m_vix.group(2) if m_vix else None,
    }


def _parse_underlying_context(text: str) -> tuple[dict | None, dict | None]:
    """Extract (metrics, analyst_ratings) from get_underlying_context output text.

    Format:
      "TICKER (Name) — EQUITY | Sector / Industry
      Focus: ...
      Price $194.83, mkt cap $4.8B, P/E 45.2 (fwd 38.1), beta 1.2, 52w $47.0-$153.1
      Analyst (data point, lags): buy (12 analysts, mean 1.8) | targets low .../mean .../high ... | dist SB.../B.../H.../S.../SS...
        recent: 2026-07-01 Firm: Buy (upgrade)"
    """
    m_name = re.search(r"^\S+ \(([^)]*)\)", text)
    m_price = re.search(r"Price \$([0-9.]+)", text)
    if not m_price:
        return None, None
    m_pe = re.search(r"P/E ([0-9.]+)", text)
    m_fwd_pe = re.search(r"\(fwd ([0-9.]+)\)", text)
    m_beta = re.search(r"beta ([0-9.]+)", text)
    m_52w = re.search(r"52w \$([0-9.]+)-\$([0-9.]+)", text)
    m_cap = re.search(r"mkt cap (\$[0-9.]+[TBMK])", text)
    metrics = {
        "price": m_price.group(1),
        "pe": m_pe.group(1) if m_pe else None,
        "forward_pe": m_fwd_pe.group(1) if m_fwd_pe else None,
        "beta": m_beta.group(1) if m_beta else None,
        "week52_low": m_52w.group(1) if m_52w else None,
        "week52_high": m_52w.group(2) if m_52w else None,
        "market_cap": m_cap.group(1) if m_cap else None,
        "name": m_name.group(1) if m_name else None,
    }

    m_rating = re.search(r"Analyst \(data point, lags\): (\S+)(?: \((\d+) analysts)?", text)
    if not m_rating:
        return metrics, None
    m_target = re.search(r"targets low ([0-9.]+)/mean ([0-9.]+)/high ([0-9.]+)", text)
    m_dist = re.search(r"dist SB(\d+)/B(\d+)/H(\d+)/S(\d+)/SS(\d+)", text)
    m_recent = re.search(r"recent: (.+)", text)
    ratings = {
        "rating": m_rating.group(1),
        "analyst_count": m_rating.group(2),
        "target_mean": m_target.group(2) if m_target else None,
        "target_high": m_target.group(3) if m_target else None,
        "target_low": m_target.group(1) if m_target else None,
        "breakdown": {
            "strongBuy": int(m_dist.group(1)), "buy": int(m_dist.group(2)),
            "hold": int(m_dist.group(3)), "sell": int(m_dist.group(4)),
            "strongSell": int(m_dist.group(5)),
        } if m_dist else None,
        "recent_changes": [c.strip() for c in m_recent.group(1).split(";")] if m_recent else [],
    }
    return metrics, ratings


def _parse_analyst_ratings(text: str) -> dict | None:
    """Extract Wall Street consensus from get_analyst_ratings output."""
    if "no analyst ratings" in text:
        return None
    m_rating = re.search(r"rating: (\S+)(?: \((\d+) analysts\))?", text)
    m_target = re.search(r"price target: mean \$([0-9.]+), high \$([0-9.]+), low \$([0-9.]+)", text)
    m_breakdown = re.search(
        r"breakdown: strongBuy (\d+), buy (\d+), hold (\d+), sell (\d+), strongSell (\d+)", text
    )
    changes = re.findall(r"(\d{4}-\d{2}-\d{2} .+?)(?:;|$)", text)
    return {
        "rating": m_rating.group(1) if m_rating else None,
        "analyst_count": m_rating.group(2) if m_rating and m_rating.group(2) else None,
        "target_mean": m_target.group(1) if m_target else None,
        "target_high": m_target.group(2) if m_target else None,
        "target_low": m_target.group(3) if m_target else None,
        "breakdown": {
            "strongBuy": int(m_breakdown.group(1)),
            "buy": int(m_breakdown.group(2)),
            "hold": int(m_breakdown.group(3)),
            "sell": int(m_breakdown.group(4)),
            "strongSell": int(m_breakdown.group(5)),
        } if m_breakdown else None,
        "recent_changes": [c.strip() for c in changes[:3]] if changes else [],
    }


def _parse_candle_patterns(text: str) -> list[dict]:
    """Extract detected patterns from identify_candle_patterns output."""
    # Output is JSON from the LLM — try to parse it
    m = re.search(r"\[.*\]", text, re.DOTALL)
    if not m:
        return []
    try:
        items = json.loads(m.group())
        patterns = []
        for item in items if isinstance(items, list) else []:
            patterns.append({
                "name": item.get("pattern") or item.get("name", ""),
                "date": item.get("date", ""),
                "signal": item.get("signal", ""),
                "interpretation": item.get("interpretation") or item.get("description", ""),
                "candles": item.get("candles", []),
            })
        return patterns
    except Exception:
        return []


def _parse_analyst_facts(text: str) -> list[dict]:
    """Extract per-analyst claims from get_analyst_facts output."""
    facts = []
    # Each line typically: "- AnalystHandle: claim text [bullish/bearish/neutral]"
    for line in text.splitlines():
        line = line.strip().lstrip("-• ").strip()
        if not line:
            continue
        m_type = re.search(r"\[(bullish|bearish|neutral)\]", line, re.IGNORECASE)
        claim_type = m_type.group(1).lower() if m_type else "neutral"
        claim = re.sub(r"\[.*?\]", "", line).strip()
        if claim:
            facts.append({"claim": claim, "claim_type": claim_type})
    return facts


def _parse_news(text: str) -> list[dict]:
    """Extract news items (title, source, summary, url) from get_underlying_context output.

    Format:
      News:
      - Title1 (Source1)
        Summary1 text...
        Read: https://...
      - Title2 (Source2)
        Summary2 text...
    """
    lines = text.splitlines()
    try:
        start = next(i for i, l in enumerate(lines) if l.strip() == "News:") + 1
    except StopIteration:
        return []
    news: list[dict] = []
    current: dict | None = None
    for line in lines[start:]:
        if line.startswith("- "):
            if current:
                news.append(current)
            m = re.match(r"^-\s(.+?)(?:\s\(([^)]+)\))?$", line)
            current = {"title": m.group(1) if m else line[2:].strip(),
                       "source": m.group(2) if m and m.group(2) else None,
                       "summary": None, "url": None}
        elif line.startswith("  ") and current is not None:
            stripped = line.strip()
            if stripped.startswith("Read: "):
                current["url"] = stripped[len("Read: "):].strip()
            else:
                current["summary"] = ((current["summary"] + " ") if current["summary"] else "") + stripped
        elif line.strip():
            break  # next section started
    if current:
        news.append(current)
    return news


def extract_options_board(ticker: str, tool_messages: list) -> str | None:
    """Verbatim (never LLM-rewritten) get_options_board output for this ticker.

    Unlike extract_detail's other parsers, this isn't decomposed into the
    shared `detail` dict -- the caller appends it straight into
    `detailed_analysis` so exact strike/OI/volume numbers are never
    paraphrased or rounded by the synthesis LLM (same "don't prose-ify
    structured data" reasoning as the analyst_digest endpoint)."""
    ticker_upper = ticker.upper()
    prefix_re = re.compile(rf"^{re.escape(ticker_upper)}\b")
    for msg in tool_messages:
        if getattr(msg, "name", "") != "get_options_board":
            continue
        content = msg.content or ""
        if prefix_re.match(content.upper()):
            return content
    return None


def extract_detail(ticker: str, tool_messages: list) -> dict:
    """Build structured detail for a ticker from all tool messages gathered in a turn."""
    ticker_upper = ticker.upper()
    detail: dict = {
        "metrics": None,
        "analyst_ratings": None,
        "volatility": None,
        "patterns": [],
        "analyst_facts": [],
        "news": [],
    }

    # Every per-ticker tool output leads with "TICKER " or "TICKER(" / "TICKER:" / "TICKER —" —
    # anchor on that prefix rather than a substring-anywhere match, so single/two-letter tickers
    # (P, F, V) don't pick up another ticker's data sitting elsewhere in the context bundle.
    prefix_re = re.compile(rf"^{re.escape(ticker_upper)}\b")

    for msg in tool_messages:
        name = getattr(msg, "name", "") or ""
        content = msg.content or ""
        content_upper = content.upper()

        if name == "get_all_analyst_facts":
            # Multi-ticker weekly digest — no per-ticker prefix by design; keep substring gating.
            if ticker_upper not in content_upper:
                continue
        elif not prefix_re.match(content_upper):
            continue

        if name == "get_market_data":
            parsed = _parse_market_data(content)
            if parsed:
                detail["metrics"] = parsed

        elif name == "get_analyst_ratings":
            parsed = _parse_analyst_ratings(content)
            if parsed:
                detail["analyst_ratings"] = parsed

        elif name == "get_underlying_context":
            metrics, ratings = _parse_underlying_context(content)
            if metrics:
                detail["metrics"] = metrics
            if ratings:
                detail["analyst_ratings"] = ratings
            news = _parse_news(content)
            if news:
                detail["news"] = news
            volatility = _parse_volatility(content)
            if volatility:
                detail["volatility"] = volatility

        elif name == "identify_candle_patterns":
            detail["patterns"] = _parse_candle_patterns(content)

        elif name in ("get_analyst_facts", "get_all_analyst_facts"):
            facts = _parse_analyst_facts(content)
            if facts:
                detail["analyst_facts"].extend(facts)

    return detail
