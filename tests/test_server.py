"""Tests for utility functions and server tool logic."""

import pytest

from youtube_mcp.utils import extract_video_id, extract_channel_identifier, format_duration, truncate_text


def test_extract_video_id_bare():
    assert extract_video_id("dQw4w9WgXcQ") == "dQw4w9WgXcQ"


def test_extract_video_id_watch_url():
    assert extract_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"


def test_extract_video_id_short_url():
    assert extract_video_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"


def test_extract_video_id_embed():
    assert extract_video_id("https://www.youtube.com/embed/dQw4w9WgXcQ") == "dQw4w9WgXcQ"


def test_extract_video_id_shorts():
    assert extract_video_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"


def test_extract_video_id_with_params():
    assert extract_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=30") == "dQw4w9WgXcQ"


def test_extract_video_id_invalid():
    with pytest.raises(ValueError):
        extract_video_id("not-a-url")


def test_extract_channel_identifier_handle():
    assert extract_channel_identifier("https://www.youtube.com/@mkbhd") == "@mkbhd"


def test_extract_channel_identifier_id():
    assert extract_channel_identifier("https://www.youtube.com/channel/UCBcRF18a7Qf58cCRy5xuWwQ") == "UCBcRF18a7Qf58cCRy5xuWwQ"


def test_extract_channel_identifier_bare():
    assert extract_channel_identifier("@mkbhd") == "@mkbhd"


def test_format_duration():
    assert format_duration(65) == "1:05"
    assert format_duration(3661) == "1:01:01"
    assert format_duration(None) is None


def test_truncate_text():
    short = "hello"
    assert truncate_text(short, 100) == short

    long = "x" * 200
    result = truncate_text(long, 100)
    assert len(result) < 200
    assert "Truncated" in result
