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


def _yt():
    if not _YT_API_KEY:
        raise RuntimeError("YOUTUBE_API_KEY not set in environment")
    return build("youtube", "v3", developerKey=_YT_API_KEY)


def _resolve_channel_id(url: str) -> str:
    """Resolve a YouTube channel URL or handle to a channel ID.

    All upstream `googleapiclient.errors.HttpError`s are translated into a
    fixed-message `RuntimeError` here so that the original exception text
    (which embeds the request URI including `key=<YOUTUBE_API_KEY>`) can
    never flow into higher-level error strings or response bodies. The
    original exception is logged server-side for diagnosis.
    """
    try:
        yt = _yt()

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
    except HttpError:
        # Do NOT include the original exception text (it contains the API
        # request URI with `key=<YOUTUBE_API_KEY>`). Log the real error and
        # raise a fixed message.
        logger.exception("youtube_monitor | YouTube Data API request failed")
        raise RuntimeError("YouTube Data API request failed") from None


def channel_exists(channel_url_or_handle: str) -> bool:
    """Check whether a YouTube channel actually exists, without fetching any
    videos. Used to validate an analyst at add-time instead of silently
    accepting a typo'd handle that will fail on every sync afterward.

    Any upstream API failure or missing configuration is treated as
    "could not verify" and returned as False. We deliberately do NOT let
    `googleapiclient.errors.HttpError` or `RuntimeError("YOUTUBE_API_KEY
    not set in environment")` propagate: `HttpError.__str__` embeds the
    full request URI including the developerKey (`key=<YOUTUBE_API_KEY>`),
    which would then be echoed into the global 500 handler response body.
    The real exception is logged server-side for diagnosis.
    """
    try:
        _resolve_channel_id(channel_url_or_handle)
        return True
    except ValueError:
        return False
    except HttpError:
        logger.exception(
            "youtube_monitor | channel_exists: upstream YouTube API error"
        )
        return False
    except RuntimeError:
        # e.g. YOUTUBE_API_KEY not set in environment.
        logger.exception(
            "youtube_monitor | channel_exists: configuration error"
        )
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

    try:
        res = yt.search().list(**params).execute()
    except HttpError:
        # Translate upstream HttpError to a safe RuntimeError: HttpError's
        # str() form embeds the request URI including the developerKey.
        logger.exception("youtube_monitor | search.list failed for channel=%s", channel_url)
        raise RuntimeError("YouTube Data API request failed") from None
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
