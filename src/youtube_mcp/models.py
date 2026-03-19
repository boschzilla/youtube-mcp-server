"""Pydantic models for YouTube MCP server return types."""

from __future__ import annotations

from pydantic import BaseModel


class VideoResult(BaseModel):
    video_id: str
    title: str
    channel: str
    channel_id: str | None = None
    duration: str | None = None
    view_count: int | None = None
    published: str | None = None
    thumbnail: str | None = None
    url: str


class VideoDetails(BaseModel):
    video_id: str
    title: str
    channel: str
    channel_id: str | None = None
    description: str | None = None
    duration: str | None = None
    view_count: int | None = None
    like_count: int | None = None
    comment_count: int | None = None
    published: str | None = None
    tags: list[str] = []
    thumbnail: str | None = None
    url: str


class TranscriptSegment(BaseModel):
    text: str
    start: float
    duration: float


class Transcript(BaseModel):
    video_id: str
    language: str
    segments: list[TranscriptSegment]
    full_text: str


class Comment(BaseModel):
    author: str
    text: str
    likes: int = 0
    published: str | None = None
    reply_count: int = 0


class CommentsResult(BaseModel):
    video_id: str
    comments: list[Comment]
    total_fetched: int


class VideoSummaryPackage(BaseModel):
    video_id: str
    title: str
    channel: str
    description: str | None = None
    duration: str | None = None
    view_count: int | None = None
    transcript_text: str | None = None
    transcript_available: bool
    url: str
