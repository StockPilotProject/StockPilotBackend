"""
Tool-calling agent graph.

  context_agent  ⇄  tools        (bounded loop: think → call tool → observe)
        │
        ▼ (no more tool calls, or hop limit reached)
   synthesis  →  END             (answer from the gathered context bundle)

The context_agent decides dynamically which tools to call to build context for the
user's question (e.g. transcript first, then candles if the analyst talks charts).
The synthesis node then produces grounded evaluations. Adding a capability = adding a
tool in app/tools/registry.py — no graph changes needed.
"""
import json
import logging
from functools import partial
from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage

from app.graph.state import AgentState
from app.tools.registry import TOOLS, make_analyst_facts_tool
from app.tools.options_board import make_options_board_tool
from app.agents.synthesis import synthesis_node
from app import config
from app.limits import MAX_TOOL_CALLS_PER_REQUEST

logger = logging.getLogger(__name__)
MAX_HOPS = 4

CONTEXT_SYSTEM = """You are StockPilot's context-gathering agent. Your ONLY job is to gather data by
calling tools so another step can evaluate the user's stocks. You do NOT answer yourself.

REQUIRED for EVERY focus stock — call ALL of these:
  1. get_underlying_context   — price, fundamentals, analyst consensus + price targets, next
                                 earnings date, VIX regime, curated news (the primary grounding —
                                 do NOT also call get_market_data/get_analyst_ratings/get_news,
                                 this tool replaces all three)
  2. identify_candle_patterns — detects candlestick patterns from the last 30 daily candles
  3. get_analyst_facts        — claims made by the user's followed analysts about this ticker

Then add context when relevant:
- If the user references a YouTube video, call get_youtube_transcript. If the analyst discusses
  chart patterns or price levels, also call get_candles for each focus stock.{options_bullet}

Gather data for EACH focus stock. Only stop once you have all three required tools called for every
focus stock{options_stop} (plus any relevant transcript/candles/news).

Focus stocks for this question: {tickers}. (Full portfolio: {portfolio}.)"""


def build_graph(llm: BaseChatModel):
    def context_agent(state: AgentState) -> dict:
        # Build user-scoped tool list (analyst_facts needs user_id)
        user_id = state.get("user_id", "")
        tools = TOOLS + [make_analyst_facts_tool(user_id)]
        trades_user = config.is_trades_user(user_id)
        if trades_user:
            tools = tools + [make_options_board_tool(user_id)]
            logger.info("context_agent | trades-gated user, get_options_board added to tool list")
        llm_with_tools = llm.bind_tools(tools)

        msgs = state.get("messages") or []
        seed = []
        if not msgs:
            portfolio = state.get("portfolio")
            options_bullet = (
                "\n- REQUIRED (not optional): if the user asks about options, open interest, or "
                "volume for a focus stock, call get_options_board for that stock."
                if trades_user else ""
            )
            options_stop = " and get_options_board (if the question is about options)" if trades_user else ""
            sys = CONTEXT_SYSTEM.format(
                portfolio=", ".join(portfolio.tickers()) if portfolio else "(none)",
                tickers=", ".join(state.get("tickers_of_interest") or []) or "(infer from the question)",
                options_bullet=options_bullet,
                options_stop=options_stop,
            )
            seed = [SystemMessage(content=sys), HumanMessage(content=state["context"])]
            msgs = seed

        hops = state.get("hops", 0)
        if hops >= MAX_HOPS:
            return {}  # force exit → synthesis

        resp = llm_with_tools.invoke(msgs)

        # Per-request tool-call fan-out budget. MAX_HOPS caps the number of LLM
        # turns; this additionally caps the TOTAL number of tool calls executed
        # across all turns, and de-duplicates identical calls within a request
        # so a single abusive /api/chat body cannot drive hundreds of blocking
        # yfinance/Gemini calls (CWE-770). We mutate resp.tool_calls in place
        # so downstream ToolNode only executes the trimmed set.
        used = int(state.get("_tool_calls_used") or 0)
        seen: dict = dict(state.get("_tool_call_cache") or {})
        tool_calls = list(getattr(resp, "tool_calls", None) or [])
        if tool_calls:
            remaining = max(0, MAX_TOOL_CALLS_PER_REQUEST - used)
            kept = []
            for tc in tool_calls:
                if len(kept) >= remaining:
                    break
                try:
                    key = (tc.get("name"), json.dumps(tc.get("args") or {}, sort_keys=True, default=str))
                except Exception:
                    key = (tc.get("name"), repr(tc.get("args")))
                if key in seen:
                    # Identical tool call already issued this request — drop it.
                    continue
                seen[key] = True
                kept.append(tc)
            dropped = len(tool_calls) - len(kept)
            if dropped:
                logger.info(
                    "context_agent | trimmed %d tool_call(s) over per-request budget/dedupe (used=%d, max=%d)",
                    dropped, used, MAX_TOOL_CALLS_PER_REQUEST,
                )
            # Overwrite the model's tool_calls so ToolNode only sees the trimmed set.
            # If direct assignment is rejected by the pydantic model, rebuild a fresh
            # AIMessage with the trimmed tool_calls so the trim is still enforced.
            try:
                resp.tool_calls = kept
            except Exception:
                try:
                    from langchain_core.messages import AIMessage
                    resp = AIMessage(
                        content=getattr(resp, "content", "") or "",
                        tool_calls=kept,
                        additional_kwargs=dict(getattr(resp, "additional_kwargs", {}) or {}),
                    )
                except Exception:
                    logger.warning("context_agent | could not rewrite tool_calls on response; trim may be ineffective")
            used += len(kept)

        return {
            "messages": seed + [resp],
            "hops": hops + 1,
            "_tools": tools,
            "_tool_calls_used": used,
            "_tool_call_cache": seen,
        }

    def route_after_agent(state: AgentState) -> str:
        last = state["messages"][-1]
        if getattr(last, "tool_calls", None):
            return "tools"
        return "synthesis"

    def make_tool_node(state: AgentState):
        tools = state.get("_tools") or TOOLS
        return ToolNode(tools).invoke(state)

    graph = StateGraph(AgentState)
    graph.add_node("context_agent", context_agent)
    graph.add_node("tools", make_tool_node)
    graph.add_node("synthesis", partial(synthesis_node, llm=llm))

    graph.set_entry_point("context_agent")
    graph.add_conditional_edges("context_agent", route_after_agent,
                                {"tools": "tools", "synthesis": "synthesis"})
    graph.add_edge("tools", "context_agent")
    graph.add_edge("synthesis", END)

    return graph.compile()
