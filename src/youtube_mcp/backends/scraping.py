"""Scraping backend using yt-dlp, scrapetube, and youtube-transcript-api."""

from __future__ import annotations

import asyncio
from functools import partial

import scrapetube
import yt_dlp

from ..models import Comment, Transcript, TranscriptSegment, VideoDetails, VideoResult
from ..utils import format_duration, TokenBucketRateLimiter


class ScrapingBackend:
    """YouTube backend using scraping libraries (no API key required)."""

    def __init__(self) -> None:
        self._semaphore = asyncio.Semaphore(3)
        self._rate_limiter = TokenBucketRateLimiter(rate=30, period=60)
        self._ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "skip_download": True,
        }

    async def _run_in_executor(self, func, *args, **kwargs):
        await self._rate_limiter.acquire()
        loop = asyncio.get_event_loop()
        async with self._semaphore:
            return await loop.run_in_executor(None, partial(func, *args, **kwargs))

    def _extract_with_ytdlp(self, url: str, opts: dict | None = None):
        merged = {**self._ydl_opts, **(opts or {})}
        with yt_dlp.YoutubeDL(merged) as ydl:
            return ydl.extract_info(url, download=False)

    async def search(self, query: str, max_results: int = 10) -> list[VideoResult]:
        def _do():
            videos = scrapetube.get_search(query, limit=max_results)
            return list(videos)

        raw = await self._run_in_executor(_do)
        results = []
        for v in raw[:max_results]:
            vid = v.get("videoId", "")
            title_runs = v.get("title", {}).get("runs", [])
            title = title_runs[0]["text"] if title_runs else v.get("title", {}).get("simpleText", "")
            channel_name = v.get("ownerText", {}).get("runs", [{}])[0].get("text", "")
            length_text = v.get("lengthText", {}).get("simpleText", None)
            view_text = v.get("viewCountText", {}).get("simpleText", "")
            view_count = _parse_view_count(view_text)
            published = v.get("publishedTimeText", {}).get("simpleText", None)
            thumb = _best_thumbnail(v.get("thumbnail", {}).get("thumbnails", []))

            results.append(VideoResult(
                video_id=vid,
                title=title,
                channel=channel_name,
                duration=length_text,
                view_count=view_count,
                published=published,
                thumbnail=thumb,
                url=f"https://www.youtube.com/watch?v={vid}",
            ))
        return results

    async def video_details(self, video_id: str) -> VideoDetails:
        url = f"https://www.youtube.com/watch?v={video_id}"
        info = await self._run_in_executor(
            self._extract_with_ytdlp, url, {"extract_flat": False}
        )
        return VideoDetails(
            video_id=video_id,
            title=info.get("title", ""),
            channel=info.get("uploader", info.get("channel", "")),
            channel_id=info.get("channel_id"),
            description=info.get("description"),
            duration=format_duration(info.get("duration")),
            view_count=info.get("view_count"),
            like_count=info.get("like_count"),
            comment_count=info.get("comment_count"),
            published=info.get("upload_date"),
            tags=info.get("tags") or [],
            thumbnail=info.get("thumbnail"),
            url=url,
        )

    async def trending(
        self, region: str = "US", max_results: int = 10
    ) -> list[VideoResult]:
        # YouTube's trending page requires JS rendering. yt-dlp and scrapetube
        # don't support it. Use yt-dlp search with sort-by view count and
        # upload-date filter as a practical proxy for trending content.
        def _do():
            url = f"ytsearch{max_results}:trending {region}"
            opts = {
                **self._ydl_opts,
                "extract_flat": False,
                "extractor_args": {"youtube:search": {"sp": ["CAMSAhAB"]}},
                # sp=CAMSAhAB = sort by view count, uploaded today
            }
            with yt_dlp.YoutubeDL(opts) as ydl:
                return ydl.extract_info(url, download=False)

        info = await self._run_in_executor(_do)
        entries = info.get("entries") or []
        results = []
        for entry in entries[:max_results]:
            vid = entry.get("id", "")
            results.append(VideoResult(
                video_id=vid,
                title=entry.get("title", ""),
                channel=entry.get("uploader", entry.get("channel", "")),
                channel_id=entry.get("channel_id"),
                duration=format_duration(entry.get("duration")),
                view_count=entry.get("view_count"),
                thumbnail=entry.get("thumbnails", [{}])[-1].get("url") if entry.get("thumbnails") else None,
                url=entry.get("url") or entry.get("webpage_url") or f"https://www.youtube.com/watch?v={vid}",
            ))
        return results

    async def comments(
        self, video_id: str, max_results: int = 20, sort_by: str = "top"
    ) -> list[Comment]:
        url = f"https://www.youtube.com/watch?v={video_id}"
        opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "extract_flat": False,
            "getcomments": True,
            "extractor_args": {"youtube": {"comment_sort": [sort_by], "max_comments": [str(max_results)]}},
        }

        info = await self._run_in_executor(self._extract_with_ytdlp, url, opts)
        raw_comments = info.get("comments") or []
        results = []
        for c in raw_comments[:max_results]:
            results.append(Comment(
                author=c.get("author", ""),
                text=c.get("text", ""),
                likes=c.get("like_count", 0) or 0,
                published=c.get("timestamp_text") or c.get("time_text"),
                reply_count=0,
            ))
        return results

    async def transcript(self, video_id: str, language: str = "en") -> Transcript:
        """Fetch transcript using youtube-transcript-api (scraping fallback)."""
        from youtube_transcript_api import YouTubeTranscriptApi

        def _do():
            ytt_api = YouTubeTranscriptApi()
            return ytt_api.fetch(video_id, languages=[language, "en"])

        fetched = await self._run_in_executor(_do)

        segments = []
        full_parts = []
        for entry in fetched:
            seg = TranscriptSegment(
                text=entry.text,
                start=entry.start,
                duration=entry.duration,
            )
            segments.append(seg)
            full_parts.append(entry.text)

        return Transcript(
            video_id=video_id,
            language=language,
            segments=segments,
            full_text=" ".join(full_parts),
        )

    async def channel_videos(
        self, channel: str, max_results: int = 10
    ) -> list[VideoResult]:
        def _do():
            # scrapetube accepts channel_url, channel_id, or channel_username
            if channel.startswith("@"):
                videos = scrapetube.get_channel(
                    channel_url=f"https://www.youtube.com/{channel}",
                    limit=max_results,
                )
            elif channel.startswith("UC"):
                videos = scrapetube.get_channel(channel_id=channel, limit=max_results)
            else:
                videos = scrapetube.get_channel(
                    channel_url=f"https://www.youtube.com/@{channel}",
                    limit=max_results,
                )
            return list(videos)

        raw = await self._run_in_executor(_do)
        results = []
        for v in raw[:max_results]:
            vid = v.get("videoId", "")
            title_runs = v.get("title", {}).get("runs", [])
            title = title_runs[0]["text"] if title_runs else ""
            channel_name = v.get("ownerText", {}).get("runs", [{}])[0].get("text", "")
            length_text = v.get("lengthText", {}).get("simpleText", None)
            view_text = v.get("viewCountText", {}).get("simpleText", "")
            view_count = _parse_view_count(view_text)
            published = v.get("publishedTimeText", {}).get("simpleText", None)
            thumb = _best_thumbnail(v.get("thumbnail", {}).get("thumbnails", []))

            results.append(VideoResult(
                video_id=vid,
                title=title,
                channel=channel_name,
                duration=length_text,
                view_count=view_count,
                published=published,
                thumbnail=thumb,
                url=f"https://www.youtube.com/watch?v={vid}",
            ))
        return results


def _parse_view_count(text: str) -> int | None:
    """Parse '1,234,567 views' or '1.2M views' into an integer."""
    if not text:
        return None
    text = text.lower().replace(",", "").replace(" views", "").replace(" view", "").strip()
    try:
        return int(text)
    except ValueError:
        pass
    multipliers = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}
    for suffix, mult in multipliers.items():
        if text.endswith(suffix):
            try:
                return int(float(text[:-1]) * mult)
            except ValueError:
                pass
    return None


def _best_thumbnail(thumbnails: list[dict]) -> str | None:
    """Pick the highest resolution thumbnail."""
    if not thumbnails:
        return None
    return max(thumbnails, key=lambda t: t.get("width", 0) * t.get("height", 0)).get("url")
