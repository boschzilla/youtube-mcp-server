"""Tests for Pydantic models."""

from youtube_mcp.models import (
    Comment,
    CommentsResult,
    Transcript,
    TranscriptSegment,
    VideoDetails,
    VideoResult,
    VideoSummaryPackage,
)


def test_video_result_minimal():
    v = VideoResult(video_id="abc123def45", title="Test", channel="Ch", url="https://youtube.com/watch?v=abc123def45")
    assert v.video_id == "abc123def45"
    assert v.view_count is None


def test_video_details_full():
    d = VideoDetails(
        video_id="abc123def45",
        title="Test Video",
        channel="Test Channel",
        description="A test",
        duration="10:30",
        view_count=1000,
        like_count=50,
        comment_count=10,
        tags=["test", "video"],
        url="https://youtube.com/watch?v=abc123def45",
    )
    assert d.like_count == 50
    assert len(d.tags) == 2


def test_transcript():
    t = Transcript(
        video_id="abc",
        language="en",
        segments=[TranscriptSegment(text="Hello", start=0.0, duration=1.5)],
        full_text="Hello",
    )
    assert len(t.segments) == 1
    assert t.segments[0].start == 0.0


def test_comments_result():
    cr = CommentsResult(
        video_id="abc",
        comments=[Comment(author="User", text="Great video!", likes=5)],
        total_fetched=1,
    )
    assert cr.comments[0].likes == 5


def test_summary_package():
    sp = VideoSummaryPackage(
        video_id="abc",
        title="Test",
        channel="Ch",
        transcript_available=False,
        url="https://youtube.com/watch?v=abc",
    )
    assert sp.transcript_text is None
