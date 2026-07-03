import logging
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage
from app.graph.state import AgentState

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the StockPilot orchestrator. Given a user context and their portfolio tickers,
identify which tickers are most relevant to the context provided.

Return a comma-separated list of relevant tickers only. If all tickers are relevant, return all of them.
If none are clearly relevant, return all tickers for a general evaluation.

Example output: AAPL, NVDA, MSFT"""


def orchestrator_node(state: AgentState, llm: BaseChatModel) -> dict:
    portfolio = state["portfolio"]
    context = state["context"]

    # If the intent router already scoped the tickers, skip the LLM call.
    preset = state.get("tickers_of_interest")
    if preset:
        logger.info("Orchestrator skipped — tickers preset by router: %s", preset)
        return {}

    logger.info("Orchestrator start | portfolio=%s | context=%.80s...",
                portfolio.tickers() if portfolio else [], context)

    if not portfolio:
        logger.warning("No portfolio found — skipping evaluation")
        return {"tickers_of_interest": []}

    all_tickers = ", ".join(portfolio.tickers())

    response = llm.invoke([
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=f"Portfolio tickers: {all_tickers}\n\nContext: {context}"),
    ])

    raw = response.content.strip()
    tickers = [t.strip().upper() for t in raw.split(",") if t.strip()]

    valid = [t for t in tickers if t in portfolio.tickers()]
    if not valid:
        valid = portfolio.tickers()

    logger.info("Orchestrator done | tickers_of_interest=%s", valid)
    return {"tickers_of_interest": valid}
