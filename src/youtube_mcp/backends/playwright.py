"""YouTube Playwright backend — browser-based scraping via Playwright."""

from __future__ import annotations

import asyncio
import re
from urllib.parse import quote_plus

from ..models import Comment, Transcript, TranscriptSegment, VideoDetails, VideoResult
from ..utils import format_duration


class PlaywrightBackend:
    """YouTube backend using Playwright headless browser.

    Extracts data from YouTube's ``ytInitialData`` and
    ``ytInitialPlayerResponse`` JS objects injected into every page load.
    Transcripts still use yt-dlp signed URLs (captions aren't in the DOM).
    """

    def __init__(self):
        self._pw = None
        self._browser = None
        self._context = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # Browser lifecycle
    # ------------------------------------------------------------------
    async def _ensure_browser(self):
        if self._browser is not None:
            return
        from playwright.async_api import async_playwright

        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"],
        )
        self._context = await self._browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="en-US",
            timezone_id="America/New_York",
        )
        # Hide webdriver flag from bot detection
        await self._context.add_init_script(
            'Object.defineProperty(navigator, "webdriver", '
            "{ get: () => undefined });"
        )
        # Cookies: dismiss consent and set locale preferences
        await self._context.add_cookies([
            {
                "name": "SOCS",
                "value": "CAISHAgCEhJnd3NfMjAyNDAyMTUtMF9SQzEaAmVuIAEaBgiA_LmuBg",
                "domain": ".youtube.com",
                "path": "/",
            },
            {
                "name": "CONSENT",
                "value": "YES+cb.20210720-07-p0.en+FX+478",
                "domain": ".youtube.com",
                "path": "/",
            },
            {
                "name": "PREF",
                "value": "gl=US&hl=en",
                "domain": ".youtube.com",
                "path": "/",
            },
        ])

    async def _get_page_data(
        self, url: str, *, extra_vars: list[str] | None = None
    ) -> dict:
        """Navigate to *url* and return ``ytInitialData`` plus any *extra_vars*.

        Returns a dict with keys ``"ytInitialData"`` (always) and one entry
        per name in *extra_vars*.
        """
        async with self._lock:
            await self._ensure_browser()
            page = await self._context.new_page()
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_timeout(2000)

                result: dict = {}
                result["ytInitialData"] = await page.evaluate(
                    "window.ytInitialData"
                )
                for var in extra_vars or []:
                    result[var] = await page.evaluate(f"window.{var}")
                return result
            finally:
                await page.close()

    # ------------------------------------------------------------------
    # Protocol methods
    # ------------------------------------------------------------------
    async def search(self, query: str, max_results: int = 10) -> list[VideoResult]:
        url = f"https://www.youtube.com/results?search_query={quote_plus(query)}"
        page_data = await self._get_page_data(url)
        data = page_data.get("ytInitialData")
        if not data:
            return []

        results: list[VideoResult] = []
        try:
            contents = (
                data["contents"]["twoColumnSearchResultsRenderer"]
                ["primaryContents"]["sectionListRenderer"]["contents"]
            )
            for section in contents:
                items = (
                    section.get("itemSectionRenderer", {}).get("contents", [])
                )
                for item in items:
                    vr = item.get("videoRenderer")
                    if not vr:
                        continue
                    results.append(self._parse_video_renderer(vr))
                    if len(results) >= max_results:
                        return results
        except (KeyError, TypeError):
            pass
        return results

    async def video_details(self, video_id: str) -> VideoDetails:
        url = f"https://www.youtube.com/watch?v={video_id}"
        page_data = await self._get_page_data(
            url, extra_vars=["ytInitialPlayerResponse"]
        )
        player = page_data.get("ytInitialPlayerResponse") or {}
        data = page_data.get("ytInitialData") or {}

        vd = player.get("videoDetails", {})
        micro = (
            player.get("microformat", {})
            .get("playerMicroformatRenderer", {})
        )

        # Like count — dig into action buttons
        like_count = self._extract_like_count(data)
        comment_count = self._extract_comment_count(data)

        duration_secs = _safe_int(vd.get("lengthSeconds"))

        return VideoDetails(
            video_id=video_id,
            title=vd.get("title", ""),
            channel=vd.get("author", ""),
            channel_id=vd.get("channelId"),
            description=vd.get("shortDescription"),
            duration=format_duration(duration_secs),
            view_count=_safe_int(vd.get("viewCount")),
            like_count=like_count,
            comment_count=comment_count,
            published=micro.get("publishDate"),
            tags=vd.get("keywords", []),
            thumbnail=f"https://i.ytimg.com/vi/{video_id}/maxresdefault.jpg",
            url=f"https://www.youtube.com/watch?v={video_id}",
        )

    async def trending(
        self, region: str = "US", max_results: int = 10
    ) -> list[VideoResult]:
        """Get trending videos by searching for popular recent uploads.

        YouTube's ``/feed/trending`` redirects to the home page for browsers
        without watch history, so we approximate trending by searching with
        ``sp=CAMSAhAB`` (sort by view count, uploaded today).
        """
        # sp=CAMSAhAB → sort by view count + uploaded today
        url = (
            f"https://www.youtube.com/results?"
            f"search_query=*&sp=CAMSAhAB&gl={region}"
        )
        page_data = await self._get_page_data(url)
        data = page_data.get("ytInitialData")
        if not data:
            return []

        results: list[VideoResult] = []
        try:
            contents = (
                data["contents"]["twoColumnSearchResultsRenderer"]
                ["primaryContents"]["sectionListRenderer"]["contents"]
            )
            for section in contents:
                items = (
                    section.get("itemSectionRenderer", {})
                    .get("contents", [])
                )
                for item in items:
                    vr = item.get("videoRenderer")
                    if not vr:
                        continue
                    results.append(self._parse_video_renderer(vr))
                    if len(results) >= max_results:
                        return results
        except (KeyError, TypeError):
            pass
        return results

    async def comments(
        self, video_id: str, max_results: int = 20, sort_by: str = "top"
    ) -> list[Comment]:
        """Fetch comments by scrolling the video page to trigger lazy load."""
        url = f"https://www.youtube.com/watch?v={video_id}"
        async with self._lock:
            await self._ensure_browser()
            page = await self._context.new_page()
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_timeout(2000)

                # Scroll to trigger comment loading
                await page.evaluate("window.scrollTo(0, 800)")
                await page.wait_for_timeout(3000)

                # Sort by newest if requested (default is top)
                if sort_by == "newest":
                    try:
                        sort_btn = page.locator(
                            "yt-sort-filter-sub-menu-renderer tp-yt-paper-toggle-button"
                        ).last
                        await sort_btn.click(timeout=5000)
                        await page.wait_for_timeout(3000)
                    except Exception:
                        pass

                # Wait for comment elements
                try:
                    await page.wait_for_selector(
                        "ytd-comment-thread-renderer", timeout=10000
                    )
                except Exception:
                    return []

                # Scroll more to load additional comments
                for _ in range(min(3, (max_results // 20) + 1)):
                    await page.evaluate(
                        "window.scrollTo(0, document.body.scrollHeight)"
                    )
                    await page.wait_for_timeout(2000)

                raw = await page.evaluate("""
                    () => {
                        const threads = document.querySelectorAll(
                            'ytd-comment-thread-renderer'
                        );
                        return Array.from(threads).map(t => {
                            const comment = t.querySelector('#comment');
                            if (!comment) return null;
                            const author =
                                comment.querySelector('#author-text span')
                                ?.textContent?.trim() || '';
                            const text =
                                comment.querySelector('#content-text')
                                ?.textContent?.trim() || '';
                            const likes =
                                comment.querySelector('#vote-count-middle')
                                ?.textContent?.trim() || '0';
                            const time =
                                comment.querySelector(
                                    '.published-time-text a, yt-formatted-string.published-time-text'
                                )?.textContent?.trim() || '';
                            const replyCount =
                                comment.closest('ytd-comment-thread-renderer')
                                ?.querySelector('#more-replies button span')
                                ?.textContent?.trim() || '0';
                            return { author, text, likes, time, replyCount };
                        }).filter(Boolean);
                    }
                """)
            finally:
                await page.close()

        results: list[Comment] = []
        for c in raw[:max_results]:
            results.append(
                Comment(
                    author=c.get("author", ""),
                    text=c.get("text", ""),
                    likes=_parse_abbrev_number(c.get("likes", "0")),
                    published=c.get("time"),
                    reply_count=_parse_abbrev_number(c.get("replyCount", "0")),
                )
            )
        return results

    async def channel_videos(
        self, channel: str, max_results: int = 10
    ) -> list[VideoResult]:
        if channel.startswith("@"):
            url = f"https://www.youtube.com/{channel}/videos"
        elif channel.startswith("UC"):
            url = f"https://www.youtube.com/channel/{channel}/videos"
        else:
            url = f"https://www.youtube.com/{channel}/videos"

        page_data = await self._get_page_data(url)
        data = page_data.get("ytInitialData")
        if not data:
            return []

        results: list[VideoResult] = []
        try:
            tabs = data["contents"]["twoColumnBrowseResultsRenderer"]["tabs"]
            for tab in tabs:
                tr = tab.get("tabRenderer", {})
                if tr.get("selected") is not True:
                    continue
                # richGridRenderer is the typical container for channel videos
                grid_items = (
                    tr.get("content", {})
                    .get("richGridRenderer", {})
                    .get("contents", [])
                )
                for item in grid_items:
                    vr = (
                        item.get("richItemRenderer", {})
                        .get("content", {})
                        .get("videoRenderer")
                    )
                    if vr:
                        results.append(self._parse_video_renderer(vr))
                        if len(results) >= max_results:
                            return results
                break
        except (KeyError, TypeError):
            pass
        return results

    async def transcript(
        self, video_id: str, language: str = "en"
    ) -> Transcript:
        """Fetch transcript via yt-dlp signed URLs + httpx download.

        Playwright can't easily intercept caption tracks, so we keep the
        proven yt-dlp approach here.
        """
        import httpx
        import yt_dlp

        loop = asyncio.get_event_loop()

        def _extract():
            opts = {
                "quiet": True,
                "no_warnings": True,
                "skip_download": True,
                "writesubtitles": True,
                "writeautomaticsub": True,
                "subtitleslangs": [language, f"{language}.*"],
            }
            with yt_dlp.YoutubeDL(opts) as ydl:
                return ydl.extract_info(
                    f"https://www.youtube.com/watch?v={video_id}",
                    download=False,
                )

        info = await loop.run_in_executor(None, _extract)

        subs = info.get("subtitles", {})
        auto_subs = info.get("automatic_captions", {})

        sub_url = None
        sub_lang = language

        for source in (subs, auto_subs):
            for lang_key in source:
                if lang_key.startswith(language):
                    for fmt in source[lang_key]:
                        if fmt.get("ext") == "json3":
                            sub_url = fmt["url"]
                            sub_lang = lang_key
                            break
                    if sub_url:
                        break
            if sub_url:
                break

        if not sub_url:
            raise ValueError(
                f"No transcript available for video {video_id} "
                f"in language '{language}'"
            )

        async with httpx.AsyncClient() as client:
            for attempt in range(4):
                resp = await client.get(sub_url, timeout=30)
                if resp.status_code == 429:
                    wait = (attempt + 1) * 15  # 15s, 30s, 45s, 60s
                    await asyncio.sleep(wait)
                    continue
                resp.raise_for_status()
                break
            else:
                resp.raise_for_status()  # raise the last 429
            caption_data = resp.json()

        segments: list[TranscriptSegment] = []
        for event in caption_data.get("events", []):
            segs = event.get("segs", [])
            text = "".join(s.get("utf8", "") for s in segs).strip()
            if text and text != "\n":
                segments.append(
                    TranscriptSegment(
                        text=text,
                        start=event.get("tStartMs", 0) / 1000.0,
                        duration=event.get("dDurationMs", 0) / 1000.0,
                    )
                )

        full_text = " ".join(s.text for s in segments)
        return Transcript(
            video_id=video_id,
            language=sub_lang,
            segments=segments,
            full_text=full_text,
        )

    async def close(self):
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()

    # ------------------------------------------------------------------
    # Parsing helpers
    # ------------------------------------------------------------------
    def _parse_video_renderer(self, vr: dict) -> VideoResult:
        """Parse a ``videoRenderer`` JSON object from ytInitialData."""
        video_id = vr.get("videoId", "")

        # Title
        title = ""
        title_runs = vr.get("title", {}).get("runs", [])
        if title_runs:
            title = title_runs[0].get("text", "")
        elif "accessibility" in vr.get("title", {}):
            title = (
                vr["title"]["accessibility"]
                .get("accessibilityData", {})
                .get("label", "")
            )

        # Channel
        channel = ""
        channel_id = None
        owner = vr.get("ownerText", {}).get("runs", [])
        if owner:
            channel = owner[0].get("text", "")
            nav = owner[0].get("navigationEndpoint", {})
            channel_id = nav.get("browseEndpoint", {}).get("browseId")
        elif vr.get("longBylineText", {}).get("runs"):
            channel = vr["longBylineText"]["runs"][0].get("text", "")

        # Duration
        duration = vr.get("lengthText", {}).get("simpleText")

        # Views
        view_count = None
        vc_text = vr.get("viewCountText", {}).get("simpleText", "")
        if vc_text:
            view_count = _parse_view_count(vc_text)
        elif vr.get("viewCountText", {}).get("runs"):
            vc_text = "".join(
                r.get("text", "") for r in vr["viewCountText"]["runs"]
            )
            view_count = _parse_view_count(vc_text)

        # Published
        published = vr.get("publishedTimeText", {}).get("simpleText", "")

        return VideoResult(
            video_id=video_id,
            title=title,
            channel=channel,
            channel_id=channel_id,
            duration=duration,
            view_count=view_count,
            published=published,
            thumbnail=f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            url=f"https://www.youtube.com/watch?v={video_id}",
        )

    @staticmethod
    def _extract_like_count(data: dict) -> int | None:
        """Try to pull like count from ytInitialData action buttons."""
        try:
            contents = (
                data["contents"]["twoColumnWatchNextResults"]["results"]
                ["results"]["contents"]
            )
            for item in contents:
                vpir = item.get("videoPrimaryInfoRenderer")
                if not vpir:
                    continue
                buttons = (
                    vpir.get("videoActions", {})
                    .get("menuRenderer", {})
                    .get("topLevelButtons", [])
                )
                for btn in buttons:
                    seg = btn.get("segmentedLikeDislikeButtonViewModel", {})
                    like_btn = seg.get("likeButtonViewModel", {}).get(
                        "likeButtonViewModel", {}
                    )
                    count_str = like_btn.get("toggleButtonViewModel", {}).get(
                        "toggleButtonViewModel", {}
                    ).get("defaultButtonViewModel", {}).get(
                        "buttonViewModel", {}
                    ).get("accessibilityText", "")
                    if count_str:
                        return _parse_view_count(count_str)
        except (KeyError, TypeError):
            pass
        return None

    @staticmethod
    def _extract_comment_count(data: dict) -> int | None:
        """Try to pull comment count from ytInitialData."""
        try:
            contents = (
                data["contents"]["twoColumnWatchNextResults"]["results"]
                ["results"]["contents"]
            )
            for item in contents:
                section = item.get("itemSectionRenderer", {})
                for c in section.get("contents", []):
                    header = c.get("commentsEntryPointHeaderRenderer", {})
                    text = (
                        header.get("commentCount", {})
                        .get("simpleText", "")
                    )
                    if text:
                        return _parse_view_count(text)
        except (KeyError, TypeError):
            pass
        return None


# ------------------------------------------------------------------
# Module-level helpers
# ------------------------------------------------------------------
def _safe_int(value) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def _parse_view_count(text: str) -> int | None:
    """Parse '1,234,567 views', '1.2M views', or just '1234'."""
    text = (
        text.lower()
        .replace(",", "")
        .replace("views", "")
        .replace("view", "")
        .replace("likes", "")
        .replace("like", "")
        .strip()
    )
    if not text or text == "no":
        return None
    try:
        if text.endswith("k"):
            return int(float(text[:-1]) * 1_000)
        if text.endswith("m"):
            return int(float(text[:-1]) * 1_000_000)
        if text.endswith("b"):
            return int(float(text[:-1]) * 1_000_000_000)
        return int(float(text))
    except ValueError:
        return None


def _parse_abbrev_number(text: str) -> int:
    """Parse abbreviated numbers like '1.2K', '3M', or plain '42'."""
    text = text.strip().replace(",", "")
    if not text:
        return 0
    try:
        if text.upper().endswith("K"):
            return int(float(text[:-1]) * 1_000)
        if text.upper().endswith("M"):
            return int(float(text[:-1]) * 1_000_000)
        return int(text)
    except ValueError:
        return 0
