"""
Research agent — for stocks the user is considering buying (not in portfolio).
Gathers live context via a bounded tool-calling loop, then synthesizes a structured
AnalysisResult per stock (kind="research" — same template as the evaluate flow, see
synthesis.py, no buy/sell verdict). Unlike the evaluate flow, this one takes conversation
history so follow-up questions ("give me detailed news on that", "how were recent
earnings") stay grounded in what was already discussed.
"""
import json
import re
import logging
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage, ToolMessage
from app.tools.registry import TOOLS, make_analyst_facts_tool, make_all_analyst_facts_tool
from app.tools.options_board import make_options_board_tool
from app.agents.detail_extraction import extract_detail, extract_options_board
from app.models.analysis import AnalysisResult
from app import config
from app.limits import MAX_TOOL_CALLS_PER_REQUEST, normalize_tickers

logger = logging.getLogger(__name__)
MAX_HOPS = 4

RESEARCH_SYSTEM = """You are StockPilot's market research assistant, gathering data by calling tools.
The user is researching a stock they don't yet own. You do NOT answer yourself — another step
turns what you gather into the final response.

REQUIRED for EVERY focus stock — call ALL of these:
  1. get_underlying_context   — price, fundamentals, analyst consensus + price targets, next
                                 earnings date, VIX regime, curated news (the primary grounding —
                                 do NOT also call get_market_data/get_analyst_ratings/get_news,
                                 this tool replaces all three)
  2. identify_candle_patterns — recent candlestick patterns and what the chart is doing
  3. get_analyst_facts        — what followed analysts say about it, if anything

Then add context when relevant to the specific question being asked:
- get_earnings_report if the user asks how recent earnings looked.
- get_candles for a longer/different period than identify_candle_patterns already covers, only
  if the user asks about a specific timeframe.
- get_youtube_transcript if the user references a video.{options_bullet}"""

RESEARCH_SYNTH_PROMPT = """You are StockPilot's market research assistant. Using ONLY the gathered
context below, the user's current question, and the conversation history for continuity, produce a
structured research summary for each focus stock. NOT a buy/sell recommendation.

Respond with ONLY a JSON array (no markdown), one object per focus stock:
[{"ticker": "...", "overview": "...", "bull_case": "...", "bear_case": "...",
  "detailed_analysis": "...", "volatility_summary": "...", "confidence": "medium"}]

confidence is exactly one of: low, medium, high

Rules:
- Return exactly ONE object for EACH focus stock.
- "overview": 2-4 sentences — current price, what the company does, and whatever is most relevant
  to the CURRENT question. If this is a follow-up asking for something specific (e.g. "detailed
  news", "how were recent earnings"), lead the overview with that.
- "bull_case"/"bear_case": grounded in the gathered data, balanced, no personal stance. Reference
  specific numbers and facts, not generic language.
- "detailed_analysis": a longer synthesis (5-8 sentences, or two short paragraphs) that weaves
  together price action & technical patterns, what Wall Street and the user's followed analysts
  think, fundamentals context (P/E, forward P/E, beta), and what recent news implies — more
  thorough than overview/bull/bear, one coherent narrative (the UI already has separate sections
  for metrics/ratings/patterns/news — don't just repeat their raw numbers, connect them). Do NOT
  cover volatility/VIX/earnings-timing here — that goes in "volatility_summary" below.
- "volatility_summary": 2-3 sentences interpreting ONLY the current VIX level/regime and how close
  the next earnings date is (a scheduled volatility event) — what that combination practically
  means for this stock's price behavior right now. Ground this STRICTLY in the VIX regime and
  days-to-earnings figures provided in the context; we do NOT have this stock's own implied
  volatility, IV rank, or options Greeks sourced yet — do not invent or estimate them. If neither
  VIX nor an earnings date is present in the context, say so briefly instead of fabricating.
- Higher confidence only when multiple independent sources agree; low confidence when grounding is
  thin — say so in the text rather than silently guessing.
- Never recommend a course of action — the user decides.
- Not financial advice."""


def _extract_json_array(text: str) -> list:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    m = re.search(r"\[.*\]", text, re.DOTALL)
    return json.loads(m.group() if m else text)


def run_research(
    llm: BaseChatModel,
    message: str,
    tickers: list[str],
    history: list[dict] | None = None,
    user_id: str = "",
) -> list[AnalysisResult]:
    logger.info("run_research | user=%s tickers=%s", user_id[:8] if user_id else "anon", tickers)
    # Defence-in-depth: /api/intent already caps and normalises these, but the
    # function is callable from tests and future entry points too. Clipping here
    # mirrors the request-layer cap (CWE-770).
    tickers = normalize_tickers(tickers)
    tools = TOOLS + [make_analyst_facts_tool(user_id), make_all_analyst_facts_tool(user_id)]
    trades_user = config.is_trades_user(user_id)
    options_bullet = ""
    if trades_user:
        tools = tools + [make_options_board_tool(user_id)]
        logger.info("run_research | trades-gated user, get_options_board added to tool list")
        options_bullet = (
            "\n- REQUIRED (not optional): if the user asks about options, open interest, or "
            "volume for a focus stock, call get_options_board for that stock."
        )
    system_content = RESEARCH_SYSTEM.format(options_bullet=options_bullet)
    llm_with_tools = llm.bind_tools(tools)
    tool_map = {t.name: t for t in tools}

    ticker_hint = f"Focus stocks: {', '.join(tickers)}. " if tickers else ""
    msgs = [SystemMessage(content=system_content)]
    for h in (history or [])[-8:]:
        role, text = h.get("role"), h.get("text", "")
        msgs.append(AIMessage(content=text) if role == "assistant" else HumanMessage(content=text))
    msgs.append(HumanMessage(content=f"{ticker_hint}{message}"))

    tool_messages: list[ToolMessage] = []
    # Per-request fan-out budget and dedupe cache. MAX_HOPS caps the number of
    # LLM turns; these additionally cap the TOTAL number of tool calls executed
    # across all turns and short-circuit identical repeated calls (CWE-770).
    tool_calls_used = 0
    tool_call_cache: dict[tuple, str] = {}
    for hop in range(MAX_HOPS):
        resp = llm_with_tools.invoke(msgs)
        msgs.append(resp)
        tool_calls = getattr(resp, "tool_calls", None)
        logger.info("run_research | hop=%d tool_calls=%s", hop,
                    [tc["name"] for tc in tool_calls] if tool_calls else [])
        if not tool_calls:
            break
        for tc in resp.tool_calls:
            if tool_calls_used >= MAX_TOOL_CALLS_PER_REQUEST:
                logger.info(
                    "run_research | per-request tool-call budget exhausted (max=%d) — dropping remaining calls",
                    MAX_TOOL_CALLS_PER_REQUEST,
                )
                out = f"tool call dropped: per-request budget of {MAX_TOOL_CALLS_PER_REQUEST} tool calls exceeded"
                tm = ToolMessage(content=str(out), tool_call_id=tc["id"], name=tc["name"])
                msgs.append(tm)
                continue
            try:
                cache_key = (tc["name"], json.dumps(tc.get("args") or {}, sort_keys=True, default=str))
            except Exception:
                cache_key = (tc["name"], repr(tc.get("args")))
            cached = tool_call_cache.get(cache_key)
            if cached is not None:
                out = cached
            else:
                tool = tool_map.get(tc["name"])
                try:
                    out = tool.invoke(tc["args"]) if tool else f"unknown tool {tc['name']}"
                except Exception as e:
                    out = f"tool error: {e}"
                tool_call_cache[cache_key] = out
                tool_calls_used += 1
            tm = ToolMessage(content=str(out), tool_call_id=tc["id"], name=tc["name"])
            msgs.append(tm)
            tool_messages.append(tm)

    # get_options_board is excluded from the synthesis bundle on purpose: its exact
    # strike/OI/volume numbers are appended verbatim below, never paraphrased by the LLM.
    bundle = "\n\n".join(
        f"[{m.name}]\n{m.content}" for m in tool_messages if m.name != "get_options_board"
    ) or "(no tool data was gathered)"
    synth_human = (
        f"CURRENT QUESTION:\n{message}\n\n"
        f"FOCUS STOCKS: {', '.join(tickers) or '(infer from the question)'}\n\n"
        f"GATHERED CONTEXT:\n{bundle}"
    )

    try:
        resp = llm.invoke([SystemMessage(content=RESEARCH_SYNTH_PROMPT), HumanMessage(content=synth_human)])
        data = _extract_json_array(resp.content)
    except Exception as e:
        logger.error("Research synthesis failed: %s", e)
        return []

    results = []
    for d in data if isinstance(data, list) else []:
        try:
            d["kind"] = "research"
            board_text = extract_options_board(d.get("ticker", ""), tool_messages)
            if board_text:
                d["detailed_analysis"] = (d.get("detailed_analysis", "") + "\n\n" + board_text).strip()
            d["detail"] = extract_detail(d.get("ticker", ""), tool_messages)
            results.append(AnalysisResult(**d))
        except Exception as ex:
            logger.warning("Research | skipped result row: %s", ex)
            continue

    logger.info("run_research | produced %d result(s)", len(results))
    return results
