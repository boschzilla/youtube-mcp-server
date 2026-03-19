"""YouTube MCP Server — FastMCP server with all tool handlers."""

from __future__ import annotations

import asyncio
from functools import partial

from mcp.server.fastmcp import FastMCP

from .config import create_backend
from .models import CommentsResult, Transcript, TranscriptSegment, VideoSummaryPackage
from .utils import extract_video_id, extract_channel_identifier, truncate_text

mcp = FastMCP(
    "YouTube MCP Server",
    instructions="Search YouTube, read transcripts and comments, find trending content",
)

_backend = None


def _get_backend():
    global _backend
    if _backend is None:
        _backend = create_backend()
    return _backend


# ---------------------------------------------------------------------------
# Tool 1: youtube_search
# ---------------------------------------------------------------------------
@mcp.tool()
async def youtube_search(query: str, max_results: int = 10) -> str:
    """Search YouTube for videos matching a query.

    Args:
        query: Search query string
        max_results: Maximum number of results (1-50, default 10)
    """
    max_results = max(1, min(50, max_results))
    backend = _get_backend()
    results = await backend.search(query, max_results)

    if not results:
        return "No results found."

    lines = [f"Found {len(results)} results for '{query}':\n"]
    for i, v in enumerate(results, 1):
        parts = [f"{i}. **{v.title}**"]
        parts.append(f"   Channel: {v.channel}")
        if v.duration:
            parts.append(f"   Duration: {v.duration}")
        if v.view_count is not None:
            parts.append(f"   Views: {v.view_count:,}")
        if v.published:
            parts.append(f"   Published: {v.published}")
        parts.append(f"   URL: {v.url}")
        lines.append("\n".join(parts))
    return "\n\n".join(lines)


# ---------------------------------------------------------------------------
# Tool 2: youtube_video_details
# ---------------------------------------------------------------------------
@mcp.tool()
async def youtube_video_details(video: str) -> str:
    """Get detailed metadata for a YouTube video.

    Args:
        video: YouTube video URL or video ID
    """
    video_id = extract_video_id(video)
    backend = _get_backend()
    d = await backend.video_details(video_id)

    lines = [
        f"# {d.title}",
        f"**Channel:** {d.channel}",
        f"**URL:** {d.url}",
    ]
    if d.duration:
        lines.append(f"**Duration:** {d.duration}")
    if d.view_count is not None:
        lines.append(f"**Views:** {d.view_count:,}")
    if d.like_count is not None:
        lines.append(f"**Likes:** {d.like_count:,}")
    if d.comment_count is not None:
        lines.append(f"**Comments:** {d.comment_count:,}")
    if d.published:
        lines.append(f"**Published:** {d.published}")
    if d.tags:
        lines.append(f"**Tags:** {', '.join(d.tags[:20])}")
    if d.description:
        lines.append(f"\n**Description:**\n{truncate_text(d.description, 2000)}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Tool 3: youtube_transcript
# ---------------------------------------------------------------------------
@mcp.tool()
async def youtube_transcript(
    video: str, language: str = "en", with_timestamps: bool = True
) -> str:
    """Get the transcript/captions for a YouTube video.

    Args:
        video: YouTube video URL or video ID
        language: Language code (default 'en')
        with_timestamps: Include timestamps (default True)
    """
    video_id = extract_video_id(video)
    transcript = await _fetch_transcript(video_id, language)

    if with_timestamps:
        lines = []
        for seg in transcript.segments:
            mins, secs = divmod(int(seg.start), 60)
            hours, mins = divmod(mins, 60)
            if hours:
                ts = f"[{hours}:{mins:02d}:{secs:02d}]"
            else:
                ts = f"[{mins}:{secs:02d}]"
            lines.append(f"{ts} {seg.text}")
        text = "\n".join(lines)
    else:
        text = transcript.full_text

    return truncate_text(
        f"Transcript for video {video_id} (language: {transcript.language}):\n\n{text}"
    )


async def _fetch_transcript(video_id: str, language: str = "en") -> Transcript:
    """Fetch transcript via the backend.

    Uses the YouTube Data API v3 captions endpoint when an API key is
    configured (ApiBackend).  Falls back to the scraping backend only if
    no API key is set.
    """
    backend = _get_backend()
    return await backend.transcript(video_id, language)


# ---------------------------------------------------------------------------
# Tool 4: youtube_trending
# ---------------------------------------------------------------------------
@mcp.tool()
async def youtube_trending(region: str = "US", max_results: int = 10) -> str:
    """Get trending YouTube videos.

    Args:
        region: ISO 3166-1 alpha-2 country code (default 'US')
        max_results: Maximum number of results (1-50, default 10)
    """
    max_results = max(1, min(50, max_results))
    backend = _get_backend()
    results = await backend.trending(region, max_results)

    if not results:
        return f"No trending videos found for region '{region}'."

    lines = [f"Trending videos in {region}:\n"]
    for i, v in enumerate(results, 1):
        parts = [f"{i}. **{v.title}**"]
        parts.append(f"   Channel: {v.channel}")
        if v.view_count is not None:
            parts.append(f"   Views: {v.view_count:,}")
        if v.duration:
            parts.append(f"   Duration: {v.duration}")
        parts.append(f"   URL: {v.url}")
        lines.append("\n".join(parts))
    return "\n\n".join(lines)


# ---------------------------------------------------------------------------
# Tool 5: youtube_comments
# ---------------------------------------------------------------------------
@mcp.tool()
async def youtube_comments(
    video: str, max_results: int = 20, sort_by: str = "top"
) -> str:
    """Read comments on a YouTube video.

    Args:
        video: YouTube video URL or video ID
        max_results: Maximum number of comments (1-100, default 20)
        sort_by: Sort order — 'top' (default) or 'newest'
    """
    video_id = extract_video_id(video)
    max_results = max(1, min(100, max_results))
    backend = _get_backend()

    comments = await backend.comments(video_id, max_results, sort_by)

    if not comments:
        return f"No comments found for video {video_id}."

    result = CommentsResult(
        video_id=video_id, comments=comments, total_fetched=len(comments)
    )

    lines = [f"Comments for video {video_id} ({result.total_fetched} fetched, sorted by {sort_by}):\n"]
    for i, c in enumerate(result.comments, 1):
        parts = [f"{i}. **{c.author}**"]
        if c.likes:
            parts[0] += f" ({c.likes} likes)"
        parts.append(f"   {c.text}")
        if c.published:
            parts.append(f"   — {c.published}")
        lines.append("\n".join(parts))
    return "\n\n".join(lines)


# ---------------------------------------------------------------------------
# Tool 6: youtube_summarize
# ---------------------------------------------------------------------------
@mcp.tool()
async def youtube_summarize(video: str, language: str = "en") -> str:
    """Get video metadata and transcript packaged for summarization.

    Returns the video title, channel, description, and full transcript text
    so you can provide a comprehensive summary.

    Args:
        video: YouTube video URL or video ID
        language: Transcript language code (default 'en')
    """
    video_id = extract_video_id(video)
    backend = _get_backend()

    # Fetch details and transcript concurrently
    details_task = asyncio.create_task(backend.video_details(video_id))
    transcript_task = asyncio.create_task(_fetch_transcript(video_id, language))

    details = await details_task
    transcript_text = None
    transcript_available = False
    try:
        transcript = await transcript_task
        transcript_text = transcript.full_text
        transcript_available = True
    except Exception:
        transcript_available = False

    pkg = VideoSummaryPackage(
        video_id=video_id,
        title=details.title,
        channel=details.channel,
        description=details.description,
        duration=details.duration,
        view_count=details.view_count,
        transcript_text=transcript_text,
        transcript_available=transcript_available,
        url=details.url,
    )

    lines = [
        f"# {pkg.title}",
        f"**Channel:** {pkg.channel}",
        f"**URL:** {pkg.url}",
    ]
    if pkg.duration:
        lines.append(f"**Duration:** {pkg.duration}")
    if pkg.view_count is not None:
        lines.append(f"**Views:** {pkg.view_count:,}")
    if pkg.description:
        lines.append(f"\n**Description:**\n{truncate_text(pkg.description, 1000)}")
    if pkg.transcript_available and pkg.transcript_text:
        lines.append(f"\n**Full Transcript:**\n{truncate_text(pkg.transcript_text, 40000)}")
    else:
        lines.append("\n**Transcript:** Not available for this video.")
    lines.append("\nPlease provide a comprehensive summary of this video.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Tool 7: youtube_channel_videos
# ---------------------------------------------------------------------------
@mcp.tool()
async def youtube_channel_videos(
    channel: str, max_results: int = 10
) -> str:
    """List recent videos from a YouTube channel.

    Args:
        channel: Channel handle (@name), channel ID (UCxxxx), or channel URL
        max_results: Maximum number of results (1-50, default 10)
    """
    channel_id = extract_channel_identifier(channel)
    max_results = max(1, min(50, max_results))
    backend = _get_backend()

    results = await backend.channel_videos(channel_id, max_results)

    if not results:
        return f"No videos found for channel '{channel}'."

    lines = [f"Recent videos from {channel}:\n"]
    for i, v in enumerate(results, 1):
        parts = [f"{i}. **{v.title}**"]
        if v.duration:
            parts.append(f"   Duration: {v.duration}")
        if v.view_count is not None:
            parts.append(f"   Views: {v.view_count:,}")
        if v.published:
            parts.append(f"   Published: {v.published}")
        parts.append(f"   URL: {v.url}")
        lines.append("\n".join(parts))
    return "\n\n".join(lines)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main():
    mcp.run()


if __name__ == "__main__":
    main()
