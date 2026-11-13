"""
General answer agent — for informational questions (summarize a video, explain a
concept, look up a fact). Uses the same tools as the evaluation agent but produces a
plain-text answer instead of structured evaluations.

A bounded tool-calling loop: think -> call tool -> observe -> ... -> text answer.
Conversation history is included so references like "the above video" resolve to a
URL mentioned in an earlier message.
"""
import json
import logging
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage, ToolMessage
from app.tools.registry import TOOLS, make_analyst_facts_tool, make_all_analyst_facts_tool
from app.limits import MAX_TOOL_CALLS_PER_REQUEST

logger = logging.getLogger(__name__)

MAX_HOPS = 4

ANSWER_SYSTEM = """You are StockPilot's assistant. Answer the user's stock-related question
clearly and concisely.

CRITICAL RULE: If the user mentions an analyst by name (e.g. "SRxTrades", "my analyst",
"the analyst I follow"), you MUST call get_all_analyst_facts FIRST. This tool retrieves
everything already ingested from that analyst — stock claims AND strategies. Do NOT ask
the user for a YouTube URL. Do NOT say you need a link. The data is already in the
knowledge base. Call the tool and summarize what it returns.

Other guidance:
- If the user provides an explicit YouTube URL or says "this video" / "the above video",
  call get_youtube_transcript on that URL.
- For stock-specific questions about a named ticker, call get_analyst_facts(ticker).
- Use get_market_data, get_news, get_analyst_ratings for live market questions about one stock.
- For broad, no-specific-stock questions (why is the market red/up today, summarize stock
  news today, how are stocks doing today), call get_market_trend for index levels + general
  market news. For "top stocks"/"biggest gainers or losers"/"most active" questions, call
  get_market_movers (category: day_gainers, day_losers, or most_actives — pick based on
  what's asked, default day_gainers).
- For general concept questions (what is a doji?), answer directly without tools.
- Be factual and concise. Not financial advice."""


def run_answer(llm: BaseChatModel, message: str, history: list[dict], user_id: str = "") -> str:
    logger.info("run_answer | user=%s message=%s", user_id[:8] if user_id else "anon", message[:80])
    try:
        tools = TOOLS + [make_analyst_facts_tool(user_id), make_all_analyst_facts_tool(user_id)]
    except Exception as e:
        logger.error("run_answer | tool build failed: %s", e)
        raise
    logger.info("run_answer | tools=%s", [t.name for t in tools])
    llm_with_tools = llm.bind_tools(tools)
    tool_map = {t.name: t for t in tools}

    msgs = [SystemMessage(content=ANSWER_SYSTEM)]
    for h in history[-8:]:
        role, text = h.get("role"), h.get("text", "")
        msgs.append(AIMessage(content=text) if role == "assistant" else HumanMessage(content=text))
    msgs.append(HumanMessage(content=message))

    # Per-request tool-call budget state (populated inside the hop loop).
    tool_calls_used = 0
    tool_call_cache: dict[tuple, str] = {}

    for hop in range(MAX_HOPS):
        resp = llm_with_tools.invoke(msgs)
        msgs.append(resp)
        tool_calls = getattr(resp, "tool_calls", None)
        logger.info("run_answer | hop=%d tool_calls=%s content_preview=%s",
                    hop, [tc["name"] for tc in tool_calls] if tool_calls else [],
                    str(resp.content)[:120])
        if not tool_calls:
            content = (resp.content or "").strip()
            if content:
                return content
            # LLM returned empty — force it to summarize what the tools returned
            forced = llm.invoke(msgs + [HumanMessage(
                content="You retrieved data from the tools above. Summarize it clearly for the user. Do not return an empty response."
            )])
            return (forced.content or "").strip() or "I retrieved some data but couldn't produce a summary. Try asking a more specific question."
        for tc in resp.tool_calls:
            # Per-request fan-out budget. MAX_HOPS caps LLM turns; this caps the
            # total number of tool invocations across all turns and dedupes
            # identical calls within a request (CWE-770).
            if tool_calls_used >= MAX_TOOL_CALLS_PER_REQUEST:
                logger.info(
                    "run_answer | per-request tool-call budget exhausted (max=%d) — dropping remaining calls",
                    MAX_TOOL_CALLS_PER_REQUEST,
                )
                out = f"tool call dropped: per-request budget of {MAX_TOOL_CALLS_PER_REQUEST} tool calls exceeded"
                msgs.append(ToolMessage(content=str(out), tool_call_id=tc["id"], name=tc["name"]))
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
            msgs.append(ToolMessage(content=str(out), tool_call_id=tc["id"], name=tc["name"]))

    # Hop budget exhausted — force a final answer from what we have.
    final = llm.invoke(msgs + [HumanMessage(content="Answer now based on what you've gathered.")])
    return (final.content or "").strip() or "I gathered some context but couldn't produce a clear answer. Try rephrasing your question."
