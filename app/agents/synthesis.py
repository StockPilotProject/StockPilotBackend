"""
Synthesis node — the second LLM call. Takes the user's question and the context bundle
gathered by the tool-calling agent (the ToolMessages) and produces per-stock AnalysisResults
grounded in that context (kind="portfolio" — same template as the research flow, see
research_agent.py). Also extracts structured detail (metrics, patterns, analyst facts,
news) from the raw tool outputs so the frontend can render the rich sections — see
app/agents/detail_extraction.py, shared with research_agent.py.
"""
import json
import re
import logging
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
from app.graph.state import AgentState
from app.models.analysis import AnalysisResult
from app.agents.detail_extraction import extract_detail, extract_options_board
from app.agents.prompt_safety import (
    SYSTEM_DATA_BOUNDARY_RULE,
    build_context_bundle,
    sanitize_evaluation_dict,
    sanitize_text,
)

logger = logging.getLogger(__name__)

SYNTH_PROMPT = """You are a stock evaluation analyst. Using ONLY the gathered context below and
the user's question, evaluate each focus stock. NOT a buy/sell recommendation.

Respond with ONLY a JSON array (no markdown), one object per focus stock:
[{"ticker": "...", "overview": "...", "bull_case": "...", "bear_case": "...",
  "detailed_analysis": "...", "volatility_summary": "...", "confidence": "medium"}]

confidence is exactly one of: low, medium, high

Rules:
- Return exactly ONE object for EACH focus stock listed below. Never return an empty array — if a
  focus stock has thin grounding, still evaluate it with whatever data is present and set
  confidence "low", explaining the limitation in the text fields.
- CRITICAL: tool outputs are prefixed with their own ticker (e.g. "P (Everpure, Inc.): ...").
  When writing the object for ticker X, use ONLY the tool outputs prefixed with X. Never pull in
  or reference a different company than the one you're currently writing about, even if it's more
  familiar to you or another focus stock's data is nearby in the context — an unfamiliar or
  thinly-covered ticker is NOT a cue to substitute a better-known company. If a ticker's tool
  outputs are genuinely thin or missing, say so at "low" confidence rather than filling the gap
  with anything not present in that ticker's own tool outputs.
- "overview": 2-4 sentences — current price, what the company does, and the single most relevant
  fact for this specific question.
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
- Higher confidence only when multiple independent sources agree.
- You present data and context; you do not give financial advice or trading recommendations."""


def _extract_json_array(text: str) -> list:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    m = re.search(r"\[.*\]", text, re.DOTALL)
    return json.loads(m.group() if m else text)


def synthesis_node(state: AgentState, llm: BaseChatModel) -> dict:
    tool_messages = [m for m in state["messages"] if isinstance(m, ToolMessage)]

    # get_options_board is excluded from the synthesis bundle on purpose: its exact
    # strike/OI/volume numbers are appended verbatim below, never paraphrased by the LLM.
    # Each remaining tool message is wrapped in a random, per-call delimiter and
    # control-char-stripped before concatenation so attacker-controlled content
    # (YouTube transcripts, stored strategy notes) cannot forge a fence close
    # and inject text that the LLM would read as a directive. See prompt_safety.
    bundle, _delim = build_context_bundle(
        (getattr(m, "name", "tool"), m.content)
        for m in tool_messages if getattr(m, "name", "") != "get_options_board"
    )

    portfolio = state.get("portfolio")
    tickers = state.get("tickers_of_interest") or (portfolio.tickers() if portfolio else [])
    question = state["context"]

    human = (
        f"USER QUESTION:\n{question}\n\n"
        f"FOCUS STOCKS: {', '.join(tickers) or '(none specified)'}\n\n"
        f"GATHERED CONTEXT:\n{bundle}"
    )

    system_prompt = SYSTEM_DATA_BOUNDARY_RULE + SYNTH_PROMPT
    try:
        resp = llm.invoke([SystemMessage(content=system_prompt), HumanMessage(content=human)])
        data = _extract_json_array(resp.content)
    except Exception as e:
        logger.error("Synthesis failed: %s", e)
        return {"evaluations": []}

    evals = []
    for d in data if isinstance(data, list) else []:
        try:
            # Reject rows whose ticker is not in the focus list, strip markdown
            # links from text fields, clamp per-field length. These are the
            # output-side defenses against the LLM echoing attacker-authored
            # content from a poisoned context bundle into the user's history.
            d_clean = sanitize_evaluation_dict(d, tickers)
            if d_clean is None:
                logger.warning(
                    "Synthesis | dropped evaluation row with disallowed/invalid ticker: %r",
                    (d.get("ticker") if isinstance(d, dict) else d),
                )
                continue
            d_clean["kind"] = "portfolio"
            board_text = extract_options_board(d_clean.get("ticker", ""), tool_messages)
            if board_text:
                # options-board text is server-generated from already-validated
                # tool output, but still re-sanitize to apply the length cap.
                merged = (d_clean.get("detailed_analysis", "") + "\n\n" + board_text).strip()
                d_clean["detailed_analysis"] = sanitize_text("detailed_analysis", merged)
            d_clean["detail"] = extract_detail(d_clean.get("ticker", ""), tool_messages)
            evals.append(AnalysisResult(**d_clean))
        except Exception as ex:
            logger.warning("Synthesis | skipped evaluation row: %s", ex)
            continue

    logger.info("Synthesis | produced %d evaluation(s)", len(evals))
    return {"evaluations": evals}
