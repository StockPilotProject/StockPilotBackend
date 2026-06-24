import re
import logging
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage
from app.graph.state import AgentState
from app.tools.youtube import get_transcript

logger = logging.getLogger(__name__)

SUMMARIZE_PROMPT = """You are a financial analyst assistant. You are given a transcript from a YouTube video by a financial analyst.

Your job is to extract what the analyst said about stocks and produce a structured summary.

Output format (plain text, no JSON):

ANALYST SUMMARY
Video: {video_id}

STOCKS MENTIONED:
- TICKER: <stance: Bullish / Bearish / Neutral> — <one sentence on what they said>
- TICKER: ...

KEY THEMES:
- <bullet point per major theme discussed>

NOTABLE QUOTES:
- "<direct quote or close paraphrase if they said something specific about a stock>"

Rules:
- Only include stocks explicitly mentioned by name or ticker in the transcript.
- Use real ticker symbols where possible (e.g., Apple → AAPL).
- If the analyst did not discuss a specific stock, do not invent one.
- Keep each stance line concise — one sentence maximum.
- If no stocks are mentioned, say "No specific stocks discussed." """

_URL_PATTERN = re.compile(r"https?://(?:www\.)?(?:youtube\.com|youtu\.be)\S+")


def youtube_agent_node(state: AgentState, llm: BaseChatModel) -> dict:
    """
    Pass-through for plain text context.
    Activates only when the user provides a YouTube URL:
      1. Fetches transcript
      2. Summarizes analyst content via LLM
      3. Replaces context with the summary so downstream nodes work unchanged
    """
    context: str = state["context"]

    if "youtube.com" not in context and "youtu.be" not in context:
        return {}

    url_match = _URL_PATTERN.search(context)
    if not url_match:
        return {}

    url = url_match.group(0)
    logger.info("YouTube | detected URL: %s", url)

    # --- Fetch transcript ---
    try:
        video_id, transcript_text = get_transcript(url)
        logger.info("YouTube | transcript fetched for %s (%d chars)", video_id, len(transcript_text))
    except ValueError as e:
        logger.error("YouTube | transcript error: %s", e)
        return {
            "context": f"[YouTube Error] {e}",
            "youtube_source": url,
        }

    # --- Summarize via LLM ---
    try:
        prompt = SUMMARIZE_PROMPT.format(video_id=video_id)
        response = llm.invoke([
            SystemMessage(content=prompt),
            HumanMessage(content=f"TRANSCRIPT:\n{transcript_text}"),
        ])
        summary = response.content.strip()
        logger.info("YouTube | summary generated (%d chars)", len(summary))
    except Exception as e:
        logger.error("YouTube | LLM summarization failed: %s", e)
        # Fallback: use raw transcript as context so pipeline doesn't die
        return {
            "context": f"[YouTube transcript — summarization failed, using raw]\n\n{transcript_text[:4000]}",
            "youtube_source": url,
        }

    return {
        "context": summary,
        "youtube_source": url,
    }
