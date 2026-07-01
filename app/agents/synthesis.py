"""
Synthesis node — the second LLM. Takes the user's question and the context bundle
gathered by the tool-calling agent (the ToolMessages) and produces per-stock
evaluations grounded in that context.
"""
import json
import re
import logging
from datetime import datetime
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
from app.graph.state import AgentState
from app.models.evaluation import StockEvaluation

logger = logging.getLogger(__name__)

SYNTH_PROMPT = """You are a stock evaluation analyst. Using ONLY the gathered context below and
the user's question, evaluate each focus stock.

Respond with ONLY a JSON array (no markdown), one object per focus stock:
[{"ticker": "...", "source": "...", "signal": "...", "stance": "Hold", "reasoning": "...", "confidence": "medium"}]

stance is exactly one of: Hold, Sell, Buy More
confidence is exactly one of: low, medium, high

Rules:
- Return exactly ONE object for EACH focus stock listed below. Never return an empty array — if a
  focus stock has thin grounding, still evaluate it with whatever data is present and set
  confidence "low", explaining the limitation in reasoning.
- Ground every evaluation in the gathered context (market data, analyst ratings, news,
  price action, analyst video transcript).
- In "source", state what you grounded on, e.g. "analyst consensus + 3mo price action + video".
- Higher confidence only when multiple independent sources agree (e.g. fundamentals + analyst
  consensus + the video all point the same way).
- You evaluate based on the context; you do not give financial advice."""


def _extract_json_array(text: str) -> list:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    m = re.search(r"\[.*\]", text, re.DOTALL)
    return json.loads(m.group() if m else text)


def synthesis_node(state: AgentState, llm: BaseChatModel) -> dict:
    context_chunks = [
        f"[{getattr(m, 'name', 'tool')}]\n{m.content}"
        for m in state["messages"] if isinstance(m, ToolMessage)
    ]
    bundle = "\n\n".join(context_chunks) or "(no tool data was gathered)"

    portfolio = state.get("portfolio")
    tickers = state.get("tickers_of_interest") or (portfolio.tickers() if portfolio else [])
    question = state["context"]

    human = (
        f"USER QUESTION:\n{question}\n\n"
        f"FOCUS STOCKS: {', '.join(tickers) or '(none specified)'}\n\n"
        f"GATHERED CONTEXT:\n{bundle}"
    )

    try:
        resp = llm.invoke([SystemMessage(content=SYNTH_PROMPT), HumanMessage(content=human)])
        data = _extract_json_array(resp.content)
    except Exception as e:
        logger.error("Synthesis failed: %s", e)
        return {"evaluations": []}

    evals = []
    for d in data if isinstance(data, list) else []:
        try:
            d["generated_at"] = datetime.utcnow()
            evals.append(StockEvaluation(**d))
        except Exception:
            continue

    logger.info("Synthesis | produced %d evaluation(s)", len(evals))
    return {"evaluations": evals}
