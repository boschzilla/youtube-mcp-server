"""Configuration and backend selection."""

from __future__ import annotations

import os
from pathlib import Path

# Load .env from project root if present
_env_path = Path(__file__).resolve().parent.parent.parent / ".env"
if _env_path.exists():
    for line in _env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def get_api_key() -> str | None:
    """Get YouTube Data API key from environment, or None."""
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    return key if key else None


def create_backend():
    """Create the appropriate backend based on configuration.

    Default: PlaywrightBackend (browser-based, no API key needed).
    Set ``YOUTUBE_BACKEND=api`` to force the Data API v3 backend.
    """
    override = os.environ.get("YOUTUBE_BACKEND", "").strip().lower()

    if override == "api":
        api_key = get_api_key()
        if api_key:
            try:
                from .backends.api import ApiBackend
                return ApiBackend(api_key)
            except ImportError:
                pass  # google-api-python-client not installed

    from .backends.playwright import PlaywrightBackend
    return PlaywrightBackend()
