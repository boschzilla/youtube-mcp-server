"""Abstract interface for YouTube backends."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from ..models import Comment, VideoDetails, VideoResult


@runtime_checkable
class YouTubeBackend(Protocol):
    """Protocol defining the YouTube backend interface."""

    async def search(
        self, query: str, max_results: int = 10
    ) -> list[VideoResult]: ...

    async def video_details(self, video_id: str) -> VideoDetails: ...

    async def trending(
        self, region: str = "US", max_results: int = 10
    ) -> list[VideoResult]: ...

    async def comments(
        self, video_id: str, max_results: int = 20, sort_by: str = "top"
    ) -> list[Comment]: ...

    async def channel_videos(
        self, channel: str, max_results: int = 10
    ) -> list[VideoResult]: ...
