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
from app.tools.registry import TOOLS

logger = logging.getLogger(__name__)

_TOOL_MAP = {t.name: t for t in TOOLS}
MAX_HOPS = 4

ANSWER_SYSTEM = """You are StockChat's assistant. Answer the user's stock-related question
clearly and concisely.

You can call tools to gather data: market data, news, analyst ratings, price action, and
YouTube transcripts. Guidance:
- If the user refers to "the above video", "this video", or a link from earlier in the
  conversation, find the YouTube URL in the conversation and call get_youtube_transcript,
  then answer from the transcript.
- Use tools only when they help; for general concept questions, answer directly.
- Be factual and concise. If you lack grounding for a claim, say so. Not financial advice."""


def run_answer(llm: BaseChatModel, message: str, history: list[dict]) -> str:
    llm_with_tools = llm.bind_tools(TOOLS)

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
            tool = _TOOL_MAP.get(tc["name"])
            try:
                out = tool.invoke(tc["args"]) if tool else f"unknown tool {tc['name']}"
            except Exception as e:
                out = f"tool error: {e}"
            msgs.append(ToolMessage(content=str(out), tool_call_id=tc["id"], name=tc["name"]))

    # Hop budget exhausted — force a final answer from what we have.
    final = llm.invoke(msgs + [HumanMessage(content="Answer now based on what you've gathered.")])
    return final.content
