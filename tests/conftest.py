"""Shared pytest fixtures for repository, services, and fake server providers."""

from __future__ import annotations

from pathlib import Path

import pytest

from ytm_manager.infrastructure.storage.repository import PlaylistRepository
from ytm_manager.infrastructure.youtube.demo_provider import DemoMusicProvider
from ytm_manager.services.playlist_service import PlaylistService
from ytm_manager.services.sync_service import SyncService


@pytest.fixture(autouse=True)
def isolate_xdg_dirs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Prevent tests from ever reading or overwriting the user's real config/data files."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))


@pytest.fixture
def repo() -> PlaylistRepository:
    repository = PlaylistRepository(":memory:")
    yield repository
    repository.close()


@pytest.fixture
def demo_provider() -> DemoMusicProvider:
    return DemoMusicProvider(latency_sec=0.0)


@pytest.fixture
def playlist_service(repo: PlaylistRepository) -> PlaylistService:
    return PlaylistService(repo)


@pytest.fixture
def sync_service(repo: PlaylistRepository, demo_provider: DemoMusicProvider) -> SyncService:
    return SyncService(repo, demo_provider)
