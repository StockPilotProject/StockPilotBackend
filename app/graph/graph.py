from functools import partial
from langgraph.graph import StateGraph, END
from langchain_core.language_models import BaseChatModel

from app.graph.state import AgentState
from app.agents.orchestrator import orchestrator_node
from app.agents.youtube_agent import youtube_agent_node
from app.agents.market_data_agent import market_data_agent_node
from app.agents.evaluation_agent import evaluation_agent_node


def build_graph(llm: BaseChatModel) -> StateGraph:
    """
    Current graph:
        youtube_agent → orchestrator → market_data_agent → evaluation_agent → END

    youtube_agent is a pass-through for plain text context.
    It only activates when the user pastes a YouTube URL.

    To add Twitter/Instagram agents:
        1. Create app/agents/twitter_agent.py
        2. Add node before orchestrator (same pattern as youtube_agent)
    """
    graph = StateGraph(AgentState)

    graph.add_node("youtube_agent", partial(youtube_agent_node, llm=llm))
    graph.add_node("orchestrator", partial(orchestrator_node, llm=llm))
    graph.add_node("market_data_agent", market_data_agent_node)
    graph.add_node("evaluation_agent", partial(evaluation_agent_node, llm=llm))

    graph.set_entry_point("youtube_agent")
    graph.add_edge("youtube_agent", "orchestrator")
    graph.add_edge("orchestrator", "market_data_agent")
    graph.add_edge("market_data_agent", "evaluation_agent")
    graph.add_edge("evaluation_agent", END)

    return graph.compile()
