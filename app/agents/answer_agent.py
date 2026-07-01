"""
General answer agent — for informational questions (summarize a video, explain a
concept, look up a fact). Uses the same tools as the evaluation agent but produces a
plain-text answer instead of structured evaluations.

A bounded tool-calling loop: think -> call tool -> observe -> ... -> text answer.
Conversation history is included so references like "the above video" resolve to a
URL mentioned in an earlier message.
"""
import logging
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage, ToolMessage
from app.tools.registry import TOOLS, make_analyst_facts_tool, make_all_analyst_facts_tool

logger = logging.getLogger(__name__)

MAX_HOPS = 4

ANSWER_SYSTEM = """You are StockChat's assistant. Answer the user's stock-related question
clearly and concisely.

You can call tools to gather data: market data, news, analyst ratings, price action,
YouTube transcripts, and ingested analyst claims (get_analyst_facts). Guidance:
- If the user asks about what a specific analyst said (e.g. "what did SRxTrades say about NVDA",
  "summarize my analyst"), call get_analyst_facts with the relevant ticker(s) to retrieve
  their ingested claims from the knowledge base. Do NOT ask for a YouTube URL — the data
  is already stored.
- If the user refers to "the above video", "this video", or a YouTube URL from earlier in
  the conversation, call get_youtube_transcript on that URL.
- Use tools only when they help; for general concept questions, answer directly.
- Be factual and concise. If you lack grounding for a claim, say so. Not financial advice."""


def run_answer(llm: BaseChatModel, message: str, history: list[dict], user_id: str = "") -> str:
    tools = TOOLS + [make_analyst_facts_tool(user_id), make_all_analyst_facts_tool(user_id)]
    llm_with_tools = llm.bind_tools(tools)
    tool_map = {t.name: t for t in tools}

    msgs = [SystemMessage(content=ANSWER_SYSTEM)]
    for h in history[-8:]:
        role, text = h.get("role"), h.get("text", "")
        msgs.append(AIMessage(content=text) if role == "assistant" else HumanMessage(content=text))
    msgs.append(HumanMessage(content=message))

    for _ in range(MAX_HOPS):
        resp = llm_with_tools.invoke(msgs)
        msgs.append(resp)
        if not getattr(resp, "tool_calls", None):
            return resp.content
        for tc in resp.tool_calls:
            tool = tool_map.get(tc["name"])
            try:
                out = tool.invoke(tc["args"]) if tool else f"unknown tool {tc['name']}"
            except Exception as e:
                out = f"tool error: {e}"
            msgs.append(ToolMessage(content=str(out), tool_call_id=tc["id"], name=tc["name"]))

    # Hop budget exhausted — force a final answer from what we have.
    final = llm.invoke(msgs + [HumanMessage(content="Answer now based on what you've gathered.")])
    return final.content
