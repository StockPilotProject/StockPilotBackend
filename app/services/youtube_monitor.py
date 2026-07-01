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

from app.tools.youtube import get_transcript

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
    """Resolve a YouTube channel URL or handle to a channel ID."""
    yt = _yt()

    m = _CHANNEL_ID_RE.search(url)
    if m:
        return m.group(1)

    m = _HANDLE_RE.search(url)
    if m:
        handle = m.group(1)
        res = yt.search().list(q=f"@{handle}", type="channel", part="id", maxResults=1).execute()
        items = res.get("items", [])
        if not items:
            raise ValueError(f"Could not resolve YouTube handle @{handle}")
        return items[0]["id"]["channelId"]

    m = _USER_RE.search(url)
    if m:
        res = yt.channels().list(forUsername=m.group(1), part="id").execute()
        items = res.get("items", [])
        if not items:
            raise ValueError(f"Could not resolve YouTube user {m.group(1)}")
        return items[0]["id"]

    # Last resort: treat the whole url/handle as a search query
    res = yt.search().list(q=url, type="channel", part="id", maxResults=1).execute()
    items = res.get("items", [])
    if not items:
        raise ValueError(f"Could not resolve YouTube channel from: {url}")
    return items[0]["id"]["channelId"]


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
    """Return transcript text for a video URL, or None if unavailable."""
    try:
        _, text = get_transcript(video_url)
        return text
    except Exception as e:
        logger.warning("transcript unavailable for %s: %s", video_url, e)
        return None
