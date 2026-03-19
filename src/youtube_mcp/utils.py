"""Utility functions for YouTube MCP server."""

from __future__ import annotations

import asyncio
import re
import time


def extract_video_id(url_or_id: str) -> str:
    """Extract a YouTube video ID from a URL or return the ID as-is."""
    url_or_id = url_or_id.strip()

    # Already a bare video ID (11 chars, alphanumeric + - _)
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", url_or_id):
        return url_or_id

    patterns = [
        r"(?:youtube\.com/watch\?.*v=|youtu\.be/|youtube\.com/embed/|youtube\.com/v/|youtube\.com/shorts/)([A-Za-z0-9_-]{11})",
    ]
    for pattern in patterns:
        m = re.search(pattern, url_or_id)
        if m:
            return m.group(1)

    raise ValueError(f"Could not extract video ID from: {url_or_id}")


def extract_channel_identifier(url_or_id: str) -> str:
    """Extract channel ID, handle, or username from a URL or return as-is."""
    url_or_id = url_or_id.strip()

    # Channel URL patterns
    m = re.search(r"youtube\.com/channel/([A-Za-z0-9_-]+)", url_or_id)
    if m:
        return m.group(1)

    m = re.search(r"youtube\.com/@([A-Za-z0-9_.-]+)", url_or_id)
    if m:
        return f"@{m.group(1)}"

    return url_or_id


def format_duration(seconds: int | float | None) -> str | None:
    """Format seconds into HH:MM:SS or MM:SS."""
    if seconds is None:
        return None
    seconds = int(seconds)
    h, remainder = divmod(seconds, 3600)
    m, s = divmod(remainder, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def truncate_text(text: str, max_chars: int = 50000) -> str:
    """Truncate text to a maximum character count."""
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"\n\n[Truncated — {len(text) - max_chars} characters omitted]"


class TokenBucketRateLimiter:
    """Simple token bucket rate limiter."""

    def __init__(self, rate: float = 30.0, period: float = 60.0):
        self.rate = rate
        self.period = period
        self.tokens = rate
        self.last_refill = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self.last_refill
            self.tokens = min(self.rate, self.tokens + elapsed * (self.rate / self.period))
            self.last_refill = now

            if self.tokens < 1:
                wait = (1 - self.tokens) * (self.period / self.rate)
                await asyncio.sleep(wait)
                self.tokens = 0
            else:
                self.tokens -= 1
