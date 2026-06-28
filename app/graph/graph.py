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
from functools import partial
from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage

from app.graph.state import AgentState
from app.tools.registry import TOOLS
from app.agents.synthesis import synthesis_node

MAX_HOPS = 4

CONTEXT_SYSTEM = """You are StockChat's context-gathering agent. Your ONLY job is to gather the
right data to answer the user's stock question by calling tools. You do NOT answer the question
yourself — another step does that.

Guidance:
- If the user references a YouTube video, FIRST call get_youtube_transcript. Then, if the analyst
  discusses chart patterns, technical setups, or price levels, ALSO call get_candles for the
  relevant tickers.
- For each stock the user asks about, gather what's relevant: get_market_data for valuation,
  get_analyst_ratings for professional consensus, get_news for current headlines, get_candles for
  price action.
- Gather only what's relevant to THIS question. When you have enough context, stop calling tools.

Portfolio tickers: {portfolio}. Focus stocks for this question: {tickers}."""


def build_graph(llm: BaseChatModel):
    llm_with_tools = llm.bind_tools(TOOLS)

    def context_agent(state: AgentState) -> dict:
        msgs = state.get("messages") or []
        seed = []
        if not msgs:
            portfolio = state.get("portfolio")
            sys = CONTEXT_SYSTEM.format(
                portfolio=", ".join(portfolio.tickers()) if portfolio else "(none)",
                tickers=", ".join(state.get("tickers_of_interest") or []) or "(infer from the question)",
            )
            seed = [SystemMessage(content=sys), HumanMessage(content=state["context"])]
            msgs = seed

        hops = state.get("hops", 0)
        if hops >= MAX_HOPS:
            return {}  # force exit → synthesis

        resp = llm_with_tools.invoke(msgs)
        return {"messages": seed + [resp], "hops": hops + 1}

    def route_after_agent(state: AgentState) -> str:
        last = state["messages"][-1]
        if getattr(last, "tool_calls", None):
            return "tools"
        return "synthesis"

    graph = StateGraph(AgentState)
    graph.add_node("context_agent", context_agent)
    graph.add_node("tools", ToolNode(TOOLS))
    graph.add_node("synthesis", partial(synthesis_node, llm=llm))

    graph.set_entry_point("context_agent")
    graph.add_conditional_edges("context_agent", route_after_agent,
                                {"tools": "tools", "synthesis": "synthesis"})
    graph.add_edge("tools", "context_agent")
    graph.add_edge("synthesis", END)

    return graph.compile()
