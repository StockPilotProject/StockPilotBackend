import os
import re
import logging
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import (
    VideoUnavailable,
    NoTranscriptFound,
    TranscriptsDisabled,
    IpBlocked,
    RequestBlocked,
)
from youtube_transcript_api.proxies import WebshareProxyConfig, GenericProxyConfig

logger = logging.getLogger(__name__)

# Max chars sent to LLM — keeps token cost low while preserving most content
MAX_TRANSCRIPT_CHARS = 12000


class TranscriptBlocked(Exception):
    """YouTube refused the request because the caller's IP is blocked/rate-limited.

    Distinct from "this video has no captions": a block is an infrastructure
    problem (typically a datacenter/Cloud Run IP that YouTube throttles), not a
    property of the video, so it must NOT be treated as "captions not ready yet"
    and retried forever against the same blocked IP. The remedy is a residential
    proxy (see `_proxy_config`), not waiting.
    """


def _proxy_config():
    """Build a proxy config for the transcript API from env, or None.

    YouTube blocks most cloud-provider IP ranges for transcript fetching, so a
    Cloud Run deployment needs to route these requests through a residential
    proxy. Configured via env so local dev (unblocked residential IP) needs
    nothing set:
      - WEBSHARE_PROXY_USERNAME / WEBSHARE_PROXY_PASSWORD → Webshare rotating
        residential proxy (the library's first-class, recommended option)
      - YT_TRANSCRIPT_PROXY_HTTP / YT_TRANSCRIPT_PROXY_HTTPS → any generic proxy
    """
    ws_user = os.getenv("WEBSHARE_PROXY_USERNAME")
    ws_pass = os.getenv("WEBSHARE_PROXY_PASSWORD")
    if ws_user and ws_pass:
        return WebshareProxyConfig(proxy_username=ws_user, proxy_password=ws_pass)

    http_url = os.getenv("YT_TRANSCRIPT_PROXY_HTTP")
    https_url = os.getenv("YT_TRANSCRIPT_PROXY_HTTPS")
    if http_url or https_url:
        return GenericProxyConfig(http_url=http_url, https_url=https_url)

    return None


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
        api = YouTubeTranscriptApi(proxy_config=_proxy_config())
        transcript = api.fetch(video_id)
        text = " ".join(t.text for t in transcript)

        if len(text) > MAX_TRANSCRIPT_CHARS:
            text = text[:MAX_TRANSCRIPT_CHARS] + "... [transcript truncated]"

        return video_id, text

    except (IpBlocked, RequestBlocked) as e:
        # YouTube is blocking this IP (common on cloud/datacenter IPs like Cloud
        # Run). Surface it as its own error type so sync can report it plainly
        # instead of mislabeling every video as "captions not ready yet".
        logger.error("Transcript fetch blocked by YouTube for %s (IP likely blocked): %s", video_id, e)
        raise TranscriptBlocked(
            f"YouTube blocked the transcript request for {video_id} — the server IP is "
            f"likely rate-limited/blocked. Configure a residential proxy "
            f"(WEBSHARE_PROXY_USERNAME/PASSWORD)."
        )
    except VideoUnavailable:
        raise ValueError(f"Video {video_id} is unavailable or private.")
    except (NoTranscriptFound, TranscriptsDisabled):
        raise ValueError(f"No transcript available for video {video_id}. The creator may have disabled captions.")
    except Exception as e:
        # The raw exception text from requests/urllib3 or the transcript library
        # can embed outbound proxy URL / credential / endpoint detail. Log it
        # server-side only and raise a redacted error for callers to relay.
        logger.error(
            "Transcript fetch failed for %s | exc_type=%s detail=%s",
            video_id, type(e).__name__, e,
        )
        raise ValueError("Could not fetch transcript")
