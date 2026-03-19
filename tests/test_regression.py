"""Regression tests — calls each MCP tool function with real network requests."""

import asyncio
import sys
import os

# Fix Windows console encoding
if sys.platform == "win32":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

PASS = "PASS"
FAIL = "FAIL"


async def test_youtube_search():
    from youtube_mcp.server import youtube_search
    result = await youtube_search("python tutorial", max_results=3)
    assert "python" in result.lower() or "tutorial" in result.lower(), "No relevant results"
    assert "URL:" in result, "Missing URLs"
    return result[:200]


async def test_youtube_video_details():
    from youtube_mcp.server import youtube_video_details
    result = await youtube_video_details("dQw4w9WgXcQ")
    assert "Rick Astley" in result or "rick" in result.lower(), "Wrong video metadata"
    assert "Views:" in result, "Missing view count"
    return result[:200]


async def test_youtube_transcript():
    from youtube_mcp.server import youtube_transcript
    result = await youtube_transcript("dQw4w9WgXcQ", language="en", with_timestamps=True)
    assert "Transcript for video" in result, "Missing transcript header"
    assert "[" in result, "Missing timestamps"
    # Should contain some lyrics
    assert len(result) > 200, "Transcript too short"
    return result[:200]


async def test_youtube_trending():
    from youtube_mcp.server import youtube_trending
    result = await youtube_trending(region="US", max_results=3)
    assert "Trending" in result, "Missing trending header"
    assert "URL:" in result, "Missing URLs"
    return result[:200]


async def test_youtube_comments():
    from youtube_mcp.server import youtube_comments
    result = await youtube_comments("dQw4w9WgXcQ", max_results=5, sort_by="top")
    assert "Comments for video" in result or "No comments" in result, "Unexpected format"
    return result[:200]


async def test_youtube_summarize():
    from youtube_mcp.server import youtube_summarize
    result = await youtube_summarize("dQw4w9WgXcQ", language="en")
    assert "Rick Astley" in result or "rick" in result.lower(), "Wrong video"
    assert "Transcript" in result, "Missing transcript section"
    return result[:200]


async def test_youtube_channel_videos():
    from youtube_mcp.server import youtube_channel_videos
    result = await youtube_channel_videos("@RickAstleyYT", max_results=3)
    assert "URL:" in result, "Missing URLs"
    return result[:200]


ALL_TESTS = [
    ("youtube_search", test_youtube_search),
    ("youtube_video_details", test_youtube_video_details),
    ("youtube_transcript", test_youtube_transcript),
    ("youtube_trending", test_youtube_trending),
    ("youtube_comments", test_youtube_comments),
    ("youtube_summarize", test_youtube_summarize),
    ("youtube_channel_videos", test_youtube_channel_videos),
]


async def main():
    results = []
    for name, func in ALL_TESTS:
        print(f"\n{'='*60}")
        print(f"Testing: {name}")
        print(f"{'='*60}")
        try:
            preview = await func()
            print(f"  Status: {PASS}")
            print(f"  Preview: {preview}...")
            results.append((name, PASS, None))
        except Exception as e:
            print(f"  Status: {FAIL}")
            print(f"  Error: {type(e).__name__}: {e}")
            results.append((name, FAIL, str(e)))

    print(f"\n{'='*60}")
    print("REGRESSION TEST SUMMARY")
    print(f"{'='*60}")
    passed = sum(1 for _, s, _ in results if s == PASS)
    failed = sum(1 for _, s, _ in results if s == FAIL)
    for name, status, err in results:
        marker = "OK" if status == PASS else "FAIL"
        line = f"  [{marker}] {name}"
        if err:
            line += f" — {err[:80]}"
        print(line)
    print(f"\n  {passed}/{len(results)} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
