"""YouTube Music provider abstraction, authentication, and live/demo implementations."""

from ytm_manager.infrastructure.youtube.auth import (
    create_browser_auth_file,
    create_browser_auth_from_cookies,
    validate_auth_file,
)
from ytm_manager.infrastructure.youtube.client import YTMusicProvider
from ytm_manager.infrastructure.youtube.demo_provider import DemoMusicProvider
from ytm_manager.infrastructure.youtube.protocol import MusicProvider

__all__ = [
    "DemoMusicProvider",
    "MusicProvider",
    "YTMusicProvider",
    "create_browser_auth_file",
    "create_browser_auth_from_cookies",
    "validate_auth_file",
]
