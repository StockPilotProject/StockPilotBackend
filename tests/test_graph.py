import pytest
from unittest.mock import MagicMock
from langchain_core.messages import AIMessage
from app.graph.graph import build_graph
from app.models.portfolio import Portfolio, Holding
import json


@pytest.fixture
def mock_llm():
    llm = MagicMock()
    return llm


def test_graph_runs_full_pipeline(mock_llm):
    # orchestrator returns relevant tickers
    orchestrator_response = AIMessage(content="AAPL, NVDA")

    # evaluation agent returns valid JSON for each ticker
    eval_response = AIMessage(content=json.dumps({
        "ticker": "AAPL",
        "source": "User context",
        "signal": "Fed rate hike signals tighter financial conditions",
        "stance": "Hold",
        "reasoning": "Rate hikes typically pressure growth stocks but AAPL has strong cash reserves.",
        "confidence": "medium",
    }))

    mock_llm.invoke.side_effect = [orchestrator_response, eval_response, eval_response]

    graph = build_graph(mock_llm)

    portfolio = Portfolio(
        user_id="test_user",
        holdings=[
            Holding(ticker="AAPL", shares=10),
            Holding(ticker="NVDA", shares=5),
        ]
    )

    result = graph.invoke({
        "user_id": "test_user",
        "portfolio": portfolio,
        "context": "Fed raised interest rates by 50 basis points today.",
        "tickers_of_interest": [],
        "evaluations": [],
        "messages": [],
    })

    assert len(result["evaluations"]) == 2
    assert result["evaluations"][0].stance in ["Hold", "Sell", "Buy More"]
