import re
import logging
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import (
    VideoUnavailable,
    NoTranscriptFound,
    TranscriptsDisabled,
)

logger = logging.getLogger(__name__)

# Max chars sent to LLM — keeps token cost low while preserving most content
MAX_TRANSCRIPT_CHARS = 12000


def extract_video_id(url: str) -> str | None:
    """Extract YouTube video ID from any common URL format."""
    patterns = [
        r"(?:v=)([a-zA-Z0-9_-]{11})",       # ?v=ID
        r"(?:youtu\.be/)([a-zA-Z0-9_-]{11})", # youtu.be/ID
        r"(?:embed/)([a-zA-Z0-9_-]{11})",     # /embed/ID
        r"(?:shorts/)([a-zA-Z0-9_-]{11})",    # /shorts/ID
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    # bare 11-char ID
    if re.fullmatch(r"[a-zA-Z0-9_-]{11}", url.strip()):
        return url.strip()
    return None


def get_transcript(url: str) -> tuple[str, str]:
    """
    Fetch transcript text from a YouTube video URL.

    Returns:
        (video_id, transcript_text)

    Raises:
        ValueError: if URL is invalid or transcript unavailable
    """
    video_id = extract_video_id(url)
    if not video_id:
        raise ValueError(f"Could not extract video ID from: {url}")

    try:
        api = YouTubeTranscriptApi()
        transcript = api.fetch(video_id)
        text = " ".join(t.text for t in transcript)

        if len(text) > MAX_TRANSCRIPT_CHARS:
            text = text[:MAX_TRANSCRIPT_CHARS] + "... [transcript truncated]"

        return video_id, text

    except VideoUnavailable:
        raise ValueError(f"Video {video_id} is unavailable or private.")
    except (NoTranscriptFound, TranscriptsDisabled):
        raise ValueError(f"No transcript available for video {video_id}. The creator may have disabled captions.")
    except Exception as e:
        logger.error("Transcript fetch failed for %s: %s", video_id, e)
        raise ValueError(f"Could not fetch transcript: {e}")
