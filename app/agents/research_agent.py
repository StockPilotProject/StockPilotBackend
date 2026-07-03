"""
Research agent — for stocks the user is considering buying (not in portfolio).
Returns market context + analyst sentiment without a buy/hold/sell verdict.
Uses the same tools as the evaluation agent but a different synthesis prompt.
"""
import logging
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
from app.tools.registry import TOOLS, make_analyst_facts_tool, make_all_analyst_facts_tool

logger = logging.getLogger(__name__)
MAX_HOPS = 4

RESEARCH_SYSTEM = """You are StockPilot's market research assistant. The user is researching a stock
they don't yet own. Your job is to give them objective market context — NOT a buy/sell recommendation.

For the stock(s) mentioned, gather and summarize:
1. Current price and recent trend (use get_market_data and get_candles)
2. Wall Street analyst sentiment (use get_analyst_ratings)
3. What followed analysts say about it, if anything (use get_analyst_facts)
4. Relevant recent news (use get_news if helpful)

Respond in clear prose. Cover: what the price is doing, what analysts think,
any relevant momentum or red flags. End with a balanced summary of the bull and
bear case based on the data — no personal stance, no "you should buy/sell"."""


def run_research(llm: BaseChatModel, message: str, tickers: list[str], user_id: str = "") -> str:
    logger.info("run_research | user=%s tickers=%s", user_id[:8] if user_id else "anon", tickers)
    tools = TOOLS + [make_analyst_facts_tool(user_id), make_all_analyst_facts_tool(user_id)]
    llm_with_tools = llm.bind_tools(tools)
    tool_map = {t.name: t for t in tools}

    ticker_hint = f"Focus stocks: {', '.join(tickers)}. " if tickers else ""
    msgs = [
        SystemMessage(content=RESEARCH_SYSTEM),
        HumanMessage(content=f"{ticker_hint}{message}"),
    ]

    for hop in range(MAX_HOPS):
        resp = llm_with_tools.invoke(msgs)
        msgs.append(resp)
        tool_calls = getattr(resp, "tool_calls", None)
        logger.info("run_research | hop=%d tool_calls=%s", hop,
                    [tc["name"] for tc in tool_calls] if tool_calls else [])
        if not tool_calls:
            content = (resp.content or "").strip()
            if content:
                return content
            forced = llm.invoke(msgs + [HumanMessage(
                content="Summarize the market context for the stock(s) above based on what the tools returned."
            )])
            return (forced.content or "").strip() or "Couldn't retrieve enough data for that stock. Try again shortly."

        for tc in resp.tool_calls:
            tool = tool_map.get(tc["name"])
            try:
                out = tool.invoke(tc["args"]) if tool else f"unknown tool {tc['name']}"
            except Exception as e:
                out = f"tool error: {e}"
            msgs.append(ToolMessage(content=str(out), tool_call_id=tc["id"], name=tc["name"]))

    final = llm.invoke(msgs + [HumanMessage(content="Summarize the market context now.")])
    return (final.content or "").strip() or "Gathered market data but couldn't produce a clear summary."
