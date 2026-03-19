"""Tests for backend implementations."""

import pytest

from youtube_mcp.backends.scraping import _parse_view_count, _best_thumbnail


def test_parse_view_count_plain():
    assert _parse_view_count("1,234,567 views") == 1234567


def test_parse_view_count_abbreviated():
    assert _parse_view_count("1.2M views") == 1_200_000
    assert _parse_view_count("500K views") == 500_000


def test_parse_view_count_empty():
    assert _parse_view_count("") is None
    assert _parse_view_count("No views") is None


def test_best_thumbnail():
    thumbs = [
        {"url": "small.jpg", "width": 120, "height": 90},
        {"url": "large.jpg", "width": 1280, "height": 720},
        {"url": "medium.jpg", "width": 480, "height": 360},
    ]
    assert _best_thumbnail(thumbs) == "large.jpg"


def test_best_thumbnail_empty():
    assert _best_thumbnail([]) is None


@pytest.mark.network
@pytest.mark.asyncio
async def test_scraping_search():
    from youtube_mcp.backends.scraping import ScrapingBackend
    backend = ScrapingBackend()
    results = await backend.search("python tutorial", max_results=3)
    assert len(results) > 0
    assert results[0].video_id


@pytest.mark.network
@pytest.mark.asyncio
async def test_scraping_video_details():
    from youtube_mcp.backends.scraping import ScrapingBackend
    backend = ScrapingBackend()
    details = await backend.video_details("dQw4w9WgXcQ")
    assert details.title
    assert details.channel
