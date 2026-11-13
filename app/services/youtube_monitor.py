"""
YouTube channel monitor.

Given an analyst's channel URL or handle, finds videos published after
last_fetched, fetches their transcripts, and returns them for ingestion.
Uses the YouTube Data API v3 for channel/video discovery, and the existing
youtube-transcript-api for transcripts.
"""
import logging
import os
import re
from datetime import datetime, timezone
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.tools.youtube import get_transcript, TranscriptBlocked

logger = logging.getLogger(__name__)

_YT_API_KEY = os.getenv("YOUTUBE_API_KEY")

# Patterns to extract channel ID / handle / username from a URL
_CHANNEL_ID_RE = re.compile(r"youtube\.com/channel/([A-Za-z0-9_-]+)")
_HANDLE_RE = re.compile(r"youtube\.com/@([A-Za-z0-9_.-]+)")
_USER_RE = re.compile(r"youtube\.com/user/([A-Za-z0-9_-]+)")

# Fixed, non-reflective message surfaced to API callers in place of a raw
# googleapiclient HttpError (whose str() embeds the request URI, which in
# turn carries the developer key as the `key=` query parameter).
YOUTUBE_LOOKUP_UNAVAILABLE_MESSAGE = "YouTube lookup temporarily unavailable"

# Scrubs `key=<value>` from any string before it reaches a log sink so the
# developer key does not end up in log aggregators via upstream URIs.
_KEY_QS_RE = re.compile(r"([?&])key=[^&\s'\"]+")


class YouTubeLookupError(RuntimeError):
    """Raised when the upstream YouTube Data API call fails for any reason
    other than a legitimate "not found" (which stays a ValueError).

    The message is a fixed, non-reflective string safe to surface to API
    callers; the original HttpError detail is logged server-side with the
    developer key redacted.
    """

    def __init__(self, message: str = YOUTUBE_LOOKUP_UNAVAILABLE_MESSAGE):
        super().__init__(message)


def _redact_key(text: str) -> str:
    """Scrub `key=<value>` from any string before logging."""
    try:
        return _KEY_QS_RE.sub(r"\1key=[REDACTED]", text)
    except Exception:
        return "[unloggable]"


def _log_http_error(where: str, exc: HttpError) -> None:
    """Log an upstream HttpError server-side with the developer key redacted."""
    status = getattr(getattr(exc, "resp", None), "status", "?")
    uri = _redact_key(getattr(exc, "uri", "") or "")
    detail = _redact_key(str(exc))
    logger.error(
        "youtube_monitor | %s: upstream HttpError status=%s uri=%s detail=%s",
        where, status, uri, detail,
    )


def _yt():
    if not _YT_API_KEY:
        raise RuntimeError("YOUTUBE_API_KEY not set in environment")
    return build("youtube", "v3", developerKey=_YT_API_KEY)


def _resolve_channel_id(url: str) -> str:
    """Resolve a YouTube channel URL or handle to a channel ID.

    Raises:
        ValueError: the channel truly does not exist (upstream 200 + empty items).
        YouTubeLookupError: the upstream YouTube Data API call failed
            (non-2xx HttpError, e.g. quotaExceeded / 400 / 5xx). The message
            is fixed and does NOT include the upstream URI or developer key.
    """
    yt = _yt()

    try:
        m = _CHANNEL_ID_RE.search(url)
        if m:
            channel_id = m.group(1)
            res = yt.channels().list(id=channel_id, part="id").execute()
            if not res.get("items"):
                raise ValueError(f"Could not find YouTube channel {channel_id}")
            return channel_id

        m = _HANDLE_RE.search(url)
        if m:
            handle = m.group(1)
            # forHandle does an exact (case-insensitive) match on the channel's real
            # @handle — unlike a text search, it won't silently resolve to some other,
            # more-popular channel with a similar name.
            res = yt.channels().list(forHandle=handle, part="id").execute()
            items = res.get("items", [])
            if not items:
                raise ValueError(f"Could not find YouTube channel @{handle}")
            return items[0]["id"]

        m = _USER_RE.search(url)
        if m:
            res = yt.channels().list(forUsername=m.group(1), part="id").execute()
            items = res.get("items", [])
            if not items:
                raise ValueError(f"Could not find YouTube user {m.group(1)}")
            return items[0]["id"]

        # Last resort: treat the whole url/handle as a search query
        res = yt.search().list(q=url, type="channel", part="id", maxResults=1).execute()
        items = res.get("items", [])
        if not items:
            raise ValueError(f"Could not find a YouTube channel matching: {url}")
        return items[0]["id"]["channelId"]
    except HttpError as e:
        _log_http_error("_resolve_channel_id", e)
        raise YouTubeLookupError() from None


def channel_exists(channel_url_or_handle: str) -> bool:
    """Check whether a YouTube channel actually exists, without fetching any
    videos. Used to validate an analyst at add-time instead of silently
    accepting a typo'd handle that will fail on every sync afterward.

    An upstream API failure (wrapped as YouTubeLookupError) is NOT swallowed
    as "doesn't exist" — it propagates so the caller can return a distinct,
    generic error instead of a false "not found". The bare `except ValueError`
    previously here allowed googleapiclient HttpError (whose stringification
    embeds `?...&key=<YOUTUBE_API_KEY>`) to escape to the global handler.
    """
    try:
        _resolve_channel_id(channel_url_or_handle)
        return True
    except ValueError:
        return False
    except HttpError as e:
        # Defence-in-depth: _resolve_channel_id already wraps HttpError, but
        # catch it here too so a future refactor can't accidentally leak the
        # raw exception (and the key= query parameter) to the global handler.
        _log_http_error("channel_exists", e)
        raise YouTubeLookupError() from None


def fetch_new_videos(channel_url: str, since: datetime | None) -> list[dict]:
    """
    Return videos published on the channel after `since` (UTC).
    Each item: {video_id, video_url, title, published_at (datetime)}
    If since is None, returns only the most recent video (first-sync safety limit).
    """
    yt = _yt()
    channel_id = _resolve_channel_id(channel_url)

    params = {
        "channelId": channel_id,
        "type": "video",
        "part": "id,snippet",
        "order": "date",
        "maxResults": 10,
    }
    if since:
        params["publishedAfter"] = since.strftime("%Y-%m-%dT%H:%M:%SZ")

    try:
        res = yt.search().list(**params).execute()
    except HttpError as e:
        _log_http_error("fetch_new_videos", e)
        raise YouTubeLookupError() from None
    items = res.get("items", [])

    if not since and items:
        items = items[:1]  # first sync: only grab the latest video

    videos = []
    for item in items:
        vid_id = item["id"].get("videoId")
        snippet = item.get("snippet", {})
        pub = snippet.get("publishedAt")
        if not vid_id:
            continue
        pub_dt = datetime.fromisoformat(pub.replace("Z", "+00:00")) if pub else None
        videos.append({
            "video_id": vid_id,
            "video_url": f"https://www.youtube.com/watch?v={vid_id}",
            "title": snippet.get("title", ""),
            "published_at": pub_dt,
        })

    logger.info("youtube_monitor | channel=%s found %d new video(s)", channel_url, len(videos))
    return videos


def fetch_transcript_for_video(video_url: str) -> str | None:
    """Return transcript text for a video URL, or None if unavailable.

    Raises TranscriptBlocked when YouTube blocks the request (IP throttling) —
    the caller must treat that as an infrastructure error, not "no captions."
    """
    try:
        _, text = get_transcript(video_url)
        return text
    except TranscriptBlocked:
        raise
    except Exception as e:
        logger.warning("transcript unavailable for %s: %s", video_url, e)
        return None
