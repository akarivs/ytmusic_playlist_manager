"""Abstract provider protocol decoupling sync logic from ytmusicapi."""

from __future__ import annotations

from typing import Protocol

from ytm_manager.domain.models import CatalogTrack, Playlist, PlaylistSortMode, PlaylistTrack


class MusicProvider(Protocol):
    """Contract implemented by both live YTMusicProvider and DemoMusicProvider."""

    @property
    def provider_name(self) -> str:
        """Human-readable name of the active provider."""
        ...

    def get_library_playlists(self) -> list[Playlist]:
        """Fetch all playlists in the user's YouTube Music library."""
        ...

    def get_playlist_tracks(self, playlist_id: str) -> tuple[Playlist, list[PlaylistTrack]]:
        """Fetch full playlist metadata and all tracks (untruncated)."""
        ...

    def add_tracks(self, playlist_id: str, video_ids: list[str]) -> dict[str, str]:
        """Add tracks to a playlist. Returns mapping video_id -> server setVideoId (if returned)."""
        ...

    def remove_tracks(
        self,
        playlist_id: str,
        items: list[tuple[str, str]],
    ) -> str:
        """Remove tracks identified by (video_id, set_video_id) tuples. Returns server status."""
        ...

    def unlike_tracks(self, video_ids: list[str]) -> str:
        """Remove like rating (INDIFFERENT) from tracks in Liked Songs (LM)."""
        ...

    def create_playlist(
        self,
        title: str,
        description: str = "",
        privacy: str = "PRIVATE",
    ) -> Playlist:
        """Create a new playlist on the server and return its metadata."""
        ...

    def edit_playlist_metadata(
        self,
        playlist_id: str,
        title: str,
        description: str = "",
        privacy: str = "PRIVATE",
    ) -> Playlist:
        """Update title, description, and privacy of an existing playlist."""
        ...

    def delete_playlist(self, playlist_id: str) -> str:
        """Permanently delete a user-owned playlist on the server."""
        ...

    def set_playlist_sort_order(
        self,
        playlist_id: str,
        sort_mode: PlaylistSortMode,
    ) -> str:
        """Apply a native YouTube Music server-side sort order (e.g. newest/oldest added)."""
        ...

    def search_catalog(
        self,
        query: str,
        filter_type: str | None = "songs",
        limit: int = 30,
    ) -> list[CatalogTrack]:
        """Search the YouTube Music online catalog for songs or videos to add to playlists."""
        ...
