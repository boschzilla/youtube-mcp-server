"""YouTube Data API v3 backend (optional, requires google-api-python-client)."""

from __future__ import annotations

import asyncio
from functools import partial

from googleapiclient.discovery import build

from ..models import Comment, Transcript, TranscriptSegment, VideoDetails, VideoResult
from ..utils import format_duration


class ApiBackend:
    """YouTube backend using the official Data API v3."""

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key
        self._youtube = build("youtube", "v3", developerKey=api_key)

    async def _run(self, func, *args, **kwargs):
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, partial(func, *args, **kwargs))

    async def search(self, query: str, max_results: int = 10) -> list[VideoResult]:
        def _do():
            req = self._youtube.search().list(
                q=query, part="snippet", type="video", maxResults=max_results
            )
            return req.execute()

        resp = await self._run(_do)
        video_ids = [item["id"]["videoId"] for item in resp.get("items", [])]
        if not video_ids:
            return []

        # Fetch statistics for view counts
        stats = await self._get_video_stats(video_ids)

        results = []
        for item in resp.get("items", []):
            vid = item["id"]["videoId"]
            snippet = item["snippet"]
            st = stats.get(vid, {})
            results.append(VideoResult(
                video_id=vid,
                title=snippet.get("title", ""),
                channel=snippet.get("channelTitle", ""),
                channel_id=snippet.get("channelId"),
                view_count=_safe_int(st.get("viewCount")),
                published=snippet.get("publishedAt"),
                thumbnail=snippet.get("thumbnails", {}).get("high", {}).get("url"),
                url=f"https://www.youtube.com/watch?v={vid}",
            ))
        return results

    async def _get_video_stats(self, video_ids: list[str]) -> dict:
        def _do():
            req = self._youtube.videos().list(
                id=",".join(video_ids), part="statistics,contentDetails"
            )
            return req.execute()

        resp = await self._run(_do)
        result = {}
        for item in resp.get("items", []):
            vid = item["id"]
            stats = item.get("statistics", {})
            cd = item.get("contentDetails", {})
            result[vid] = {**stats, "duration": cd.get("duration")}
        return result

    async def video_details(self, video_id: str) -> VideoDetails:
        def _do():
            req = self._youtube.videos().list(
                id=video_id, part="snippet,statistics,contentDetails"
            )
            return req.execute()

        resp = await self._run(_do)
        items = resp.get("items", [])
        if not items:
            raise ValueError(f"Video not found: {video_id}")

        item = items[0]
        snippet = item["snippet"]
        stats = item.get("statistics", {})
        cd = item.get("contentDetails", {})

        return VideoDetails(
            video_id=video_id,
            title=snippet.get("title", ""),
            channel=snippet.get("channelTitle", ""),
            channel_id=snippet.get("channelId"),
            description=snippet.get("description"),
            duration=_parse_iso_duration(cd.get("duration")),
            view_count=_safe_int(stats.get("viewCount")),
            like_count=_safe_int(stats.get("likeCount")),
            comment_count=_safe_int(stats.get("commentCount")),
            published=snippet.get("publishedAt"),
            tags=snippet.get("tags", []),
            thumbnail=snippet.get("thumbnails", {}).get("high", {}).get("url"),
            url=f"https://www.youtube.com/watch?v={video_id}",
        )

    async def trending(
        self, region: str = "US", max_results: int = 10
    ) -> list[VideoResult]:
        def _do():
            req = self._youtube.videos().list(
                part="snippet,statistics",
                chart="mostPopular",
                regionCode=region,
                maxResults=max_results,
            )
            return req.execute()

        resp = await self._run(_do)
        results = []
        for item in resp.get("items", []):
            vid = item["id"]
            snippet = item["snippet"]
            stats = item.get("statistics", {})
            results.append(VideoResult(
                video_id=vid,
                title=snippet.get("title", ""),
                channel=snippet.get("channelTitle", ""),
                channel_id=snippet.get("channelId"),
                view_count=_safe_int(stats.get("viewCount")),
                published=snippet.get("publishedAt"),
                thumbnail=snippet.get("thumbnails", {}).get("high", {}).get("url"),
                url=f"https://www.youtube.com/watch?v={vid}",
            ))
        return results

    async def comments(
        self, video_id: str, max_results: int = 20, sort_by: str = "top"
    ) -> list[Comment]:
        order = "relevance" if sort_by == "top" else "time"

        def _do():
            req = self._youtube.commentThreads().list(
                videoId=video_id,
                part="snippet",
                order=order,
                maxResults=min(max_results, 100),
                textFormat="plainText",
            )
            return req.execute()

        resp = await self._run(_do)
        results = []
        for item in resp.get("items", []):
            top = item["snippet"]["topLevelComment"]["snippet"]
            results.append(Comment(
                author=top.get("authorDisplayName", ""),
                text=top.get("textDisplay", ""),
                likes=top.get("likeCount", 0),
                published=top.get("publishedAt"),
                reply_count=item["snippet"].get("totalReplyCount", 0),
            ))
        return results

    async def channel_videos(
        self, channel: str, max_results: int = 10
    ) -> list[VideoResult]:
        # Resolve channel handle to ID if needed
        channel_id = channel
        if channel.startswith("@"):
            channel_id = await self._resolve_handle(channel)

        def _do():
            req = self._youtube.search().list(
                channelId=channel_id,
                part="snippet",
                type="video",
                order="date",
                maxResults=max_results,
            )
            return req.execute()

        resp = await self._run(_do)
        results = []
        for item in resp.get("items", []):
            vid = item["id"]["videoId"]
            snippet = item["snippet"]
            results.append(VideoResult(
                video_id=vid,
                title=snippet.get("title", ""),
                channel=snippet.get("channelTitle", ""),
                channel_id=snippet.get("channelId"),
                published=snippet.get("publishedAt"),
                thumbnail=snippet.get("thumbnails", {}).get("high", {}).get("url"),
                url=f"https://www.youtube.com/watch?v={vid}",
            ))
        return results

    async def transcript(self, video_id: str, language: str = "en") -> Transcript:
        """Fetch transcript via YouTube Data API + yt-dlp signed URLs.

        1. captions.list (API, 50 quota units) to verify captions exist
        2. yt-dlp to extract signed timedtext download URLs
        3. httpx to download the JSON3 caption data
        No scraping libraries, no OAuth, no IP-ban risk.
        """
        import json as _json

        import httpx
        import yt_dlp

        # Step 1: verify captions exist via API (50 quota units)
        def _list_captions():
            req = self._youtube.captions().list(
                videoId=video_id, part="snippet"
            )
            return req.execute()

        resp = await self._run(_list_captions)
        if not resp.get("items"):
            raise ValueError(f"No captions available for video {video_id}")

        # Step 2: extract signed subtitle URLs via yt-dlp
        def _get_sub_urls():
            opts = {
                "quiet": True, "no_warnings": True, "skip_download": True,
                "writesubtitles": True, "writeautomaticsub": True,
            }
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(
                    f"https://www.youtube.com/watch?v={video_id}", download=False
                )
            return info.get("subtitles", {}), info.get("automatic_captions", {})

        subs, auto_subs = await self._run(_get_sub_urls)

        # Pick best: manual in requested lang > auto in requested lang > any manual > any auto
        sub_url = None
        actual_lang = language
        for source, label in [(subs, "manual"), (auto_subs, "auto")]:
            for lang_key in [language, f"{language}-orig"]:
                if lang_key in source:
                    for fmt in source[lang_key]:
                        if fmt.get("ext") == "json3":
                            sub_url = fmt["url"]
                            actual_lang = lang_key.split("-")[0]
                            break
                    if sub_url:
                        break
            if sub_url:
                break

        if not sub_url:
            # Try first available language
            for source in [subs, auto_subs]:
                for lang_key, formats in source.items():
                    for fmt in formats:
                        if fmt.get("ext") == "json3":
                            sub_url = fmt["url"]
                            actual_lang = lang_key.split("-")[0]
                            break
                    if sub_url:
                        break
                if sub_url:
                    break

        if not sub_url:
            raise ValueError(f"No downloadable captions found for video {video_id}")

        # Step 3: download JSON3 caption data (with retry on 429)
        max_retries = 4
        async with httpx.AsyncClient() as client:
            for attempt in range(max_retries):
                r = await client.get(sub_url, follow_redirects=True)
                if r.status_code == 429:
                    wait = (attempt + 1) * 15  # 15s, 30s, 45s, 60s
                    if attempt < max_retries - 1:
                        await asyncio.sleep(wait)
                        continue
                    r.raise_for_status()
                r.raise_for_status()
                break
            data = r.json()

        # Parse JSON3 format
        segments = []
        full_parts = []
        for event in data.get("events", []):
            start_ms = event.get("tStartMs", 0)
            dur_ms = event.get("dDurationMs", 0)
            segs = event.get("segs", [])
            text = "".join(s.get("utf8", "") for s in segs).strip()
            if not text or text == "\n":
                continue
            text = text.replace("\n", " ")
            segments.append(TranscriptSegment(
                text=text,
                start=start_ms / 1000.0,
                duration=dur_ms / 1000.0,
            ))
            full_parts.append(text)

        if not segments:
            raise ValueError(f"Caption data empty for video {video_id}")

        return Transcript(
            video_id=video_id,
            language=actual_lang,
            segments=segments,
            full_text=" ".join(full_parts),
        )

    async def _resolve_handle(self, handle: str) -> str:
        def _do():
            req = self._youtube.channels().list(
                forHandle=handle.lstrip("@"), part="id"
            )
            return req.execute()

        resp = await self._run(_do)
        items = resp.get("items", [])
        if not items:
            raise ValueError(f"Channel not found: {handle}")
        return items[0]["id"]


def _safe_int(val) -> int | None:
    if val is None:
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


def _parse_iso_duration(iso: str | None) -> str | None:
    """Convert ISO 8601 duration (PT1H2M3S) to HH:MM:SS."""
    if not iso:
        return None
    import re
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso)
    if not m:
        return iso
    h, mins, s = (int(x) if x else 0 for x in m.groups())
    return format_duration(h * 3600 + mins * 60 + s)
