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
import time
from datetime import datetime, timezone
from threading import Lock
from googleapiclient.discovery import build

from app.tools.youtube import get_transcript, TranscriptBlocked

logger = logging.getLogger(__name__)

_YT_API_KEY = os.getenv("YOUTUBE_API_KEY")

# Patterns to extract channel ID / handle / username from a URL
_CHANNEL_ID_RE = re.compile(r"youtube\.com/channel/([A-Za-z0-9_-]+)")
_HANDLE_RE = re.compile(r"youtube\.com/@([A-Za-z0-9_.-]+)")
_USER_RE = re.compile(r"youtube\.com/user/([A-Za-z0-9_-]+)")

# Short-lived negative cache for channel-resolution failures. One tenant
# retrying the same bogus handle in a loop must not keep spending shared
# YouTube Data API quota — after the first miss we remember "not found" for
# a few minutes and short-circuit the API call entirely.
_NEG_CACHE_TTL_SECONDS = 300
_NEG_CACHE_MAX_ENTRIES = 1024
_neg_cache: dict[str, float] = {}
_neg_cache_lock = Lock()


def _neg_cache_get(key: str) -> bool:
    now = time.monotonic()
    with _neg_cache_lock:
        exp = _neg_cache.get(key)
        if exp is None:
            return False
        if exp < now:
            _neg_cache.pop(key, None)
            return False
        return True


def _neg_cache_put(key: str) -> None:
    now = time.monotonic()
    with _neg_cache_lock:
        # Opportunistic eviction so a flood of distinct bad handles can't
        # grow this map without bound.
        if len(_neg_cache) >= _NEG_CACHE_MAX_ENTRIES:
            for k, exp in list(_neg_cache.items()):
                if exp < now:
                    _neg_cache.pop(k, None)
            if len(_neg_cache) >= _NEG_CACHE_MAX_ENTRIES:
                # Still full of fresh entries — drop an arbitrary one.
                _neg_cache.pop(next(iter(_neg_cache)), None)
        _neg_cache[key] = now + _NEG_CACHE_TTL_SECONDS


def _yt():
    if not _YT_API_KEY:
        raise RuntimeError("YOUTUBE_API_KEY not set in environment")
    return build("youtube", "v3", developerKey=_YT_API_KEY)


def _resolve_channel_id(url: str) -> str:
    """Resolve a YouTube channel URL or handle to a channel ID.

    Only the cheap `channels.list` lookups (1 quota unit) are used — the
    former `search.list(q=...)` fallback (100 quota units, and prone to
    resolving to an unintended popular channel) has been removed. Inputs
    that don't match a channel-id / @handle / /user/ URL raise ValueError
    without spending any quota.
    """
    cache_key = url.strip().lower()
    if _neg_cache_get(cache_key):
        raise ValueError(f"Could not find a YouTube channel matching: {url}")

    yt = _yt()

    m = _CHANNEL_ID_RE.search(url)
    if m:
        channel_id = m.group(1)
        res = yt.channels().list(id=channel_id, part="id").execute()
        if not res.get("items"):
            _neg_cache_put(cache_key)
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
            _neg_cache_put(cache_key)
            raise ValueError(f"Could not find YouTube channel @{handle}")
        return items[0]["id"]

    m = _USER_RE.search(url)
    if m:
        res = yt.channels().list(forUsername=m.group(1), part="id").execute()
        items = res.get("items", [])
        if not items:
            _neg_cache_put(cache_key)
            raise ValueError(f"Could not find YouTube user {m.group(1)}")
        return items[0]["id"]

    # No search.list fallback: an input that doesn't look like a channel URL
    # or an @handle URL is rejected without spending shared project quota.
    _neg_cache_put(cache_key)
    raise ValueError(f"Could not find a YouTube channel matching: {url}")


def channel_exists(channel_url_or_handle: str) -> bool:
    """Check whether a YouTube channel actually exists, without fetching any
    videos. Used to validate an analyst at add-time instead of silently
    accepting a typo'd handle that will fail on every sync afterward."""
    try:
        _resolve_channel_id(channel_url_or_handle)
        return True
    except ValueError:
        return False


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

    res = yt.search().list(**params).execute()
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
