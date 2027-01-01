"""Domain entities for playlists, tracks, and server sync state tracking."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from uuid import uuid4


def utc_now() -> datetime:
    """Return timezone-aware current UTC timestamp."""
    return datetime.now(UTC)


class TrackSyncState(StrEnum):
    """Per-track synchronization state shown directly in the playlist table."""

    SYNCED = "synced"
    PENDING_ADD = "pending_add"
    PENDING_REMOVE = "pending_remove"
    SYNCING = "syncing"
    FAILED = "failed"


class OperationType(StrEnum):
    """Types of mutations queued in the local outbox."""

    ADD_TRACK = "add_track"
    REMOVE_TRACK = "remove_track"
    UNLIKE_TRACK = "unlike_track"
    MOVE_TRACK = "move_track"
    CREATE_PLAYLIST = "create_playlist"
    EDIT_PLAYLIST = "edit_playlist"
    DELETE_PLAYLIST = "delete_playlist"
    SORT_PLAYLIST = "sort_playlist"


class PlaylistSortMode(StrEnum):
    """Server-side playlist sort orders supported by YouTube Music."""

    NEWEST_FIRST = "NEWEST_FIRST"
    NEWEST_LAST = "NEWEST_LAST"
    MANUAL = "MANUAL"
    TITLE = "TITLE"
    ARTIST = "ARTIST"
    ALBUM = "ALBUM"


class OperationStatus(StrEnum):
    """Lifecycle status of an outbox sync operation."""

    PENDING = "pending"
    SYNCING = "syncing"
    ACCEPTED = "accepted"
    FAILED = "failed"
    DISCARDED = "discarded"


@dataclass
class Playlist:
    """Represents a YouTube Music playlist cached locally."""

    playlist_id: str
    title: str
    description: str = ""
    track_count: int = 0
    privacy: str = "PRIVATE"
    is_editable: bool = True
    last_synced_at: datetime | None = None
    pending_count: int = 0
    failed_count: int = 0


@dataclass
class PlaylistTrack:
    """Represents a single track entry inside a specific playlist."""

    row_id: str
    playlist_id: str
    video_id: str
    title: str
    artists: str
    album: str = ""
    duration: str = ""
    duration_seconds: int = 0
    position: int = 0
    set_video_id: str | None = None
    thumbnail_url: str = ""
    is_available: bool = True
    sync_state: TrackSyncState = TrackSyncState.SYNCED
    last_error: str | None = None
    updated_at: datetime = field(default_factory=utc_now)

    @staticmethod
    def build_row_id(
        playlist_id: str,
        video_id: str,
        set_video_id: str | None = None,
        fallback_index: int | None = None,
    ) -> str:
        """Create a deterministic row ID that safely differentiates duplicate tracks."""
        if set_video_id:
            return f"{playlist_id}::sv::{set_video_id}"
        if fallback_index is not None:
            return f"{playlist_id}::idx::{video_id}::{fallback_index}"
        return f"{playlist_id}::local::{video_id}::{uuid4().hex[:10]}"


@dataclass
class SyncOperation:
    """Represents a staged or server-confirmed mutation in the local outbox."""

    op_id: str
    op_type: OperationType
    status: OperationStatus
    source_playlist_id: str
    source_playlist_title: str
    video_id: str
    track_title: str
    track_artists: str = ""
    target_playlist_id: str | None = None
    target_playlist_title: str | None = None
    source_row_id: str | None = None
    target_row_id: str | None = None
    set_video_id: str | None = None
    add_completed: bool = False
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)
    accepted_at: datetime | None = None
    attempts: int = 0
    server_message: str | None = None
    error_message: str | None = None

    @staticmethod
    def new_id() -> str:
        return uuid4().hex


@dataclass(frozen=True)
class SyncSummary:
    """Aggregate sync counters for header pills and status indicators."""

    pending: int = 0
    syncing: int = 0
    accepted: int = 0
    failed: int = 0

    @property
    def needs_attention(self) -> int:
        return self.pending + self.failed


@dataclass(frozen=True)
class GlobalSearchHit:
    """Single cross-playlist search match returned from the local SQLite cache."""

    track: PlaylistTrack
    playlist_title: str
    playlist_editable: bool


@dataclass(frozen=True)
class CatalogTrack:
    """Track or video returned from YouTube Music online catalog search (or backup import)."""

    video_id: str
    title: str
    artists: str = ""
    album: str = ""
    duration: str = ""
    duration_seconds: int = 0
    thumbnail_url: str = ""
    result_type: str = "song"


@dataclass(frozen=True)
class PlaylistStats:
    """Factual statistics for a single cached playlist."""

    playlist_id: str
    playlist_title: str
    track_count: int
    total_duration_seconds: int
    avg_duration_seconds: int
    unique_artists: int
    duplicate_count: int
    unavailable_count: int
    top_artists: list[tuple[str, int]]
    longest_track: PlaylistTrack | None = None


@dataclass(frozen=True)
class LibraryStats:
    """Factual statistics aggregated across all cached playlists."""

    playlist_count: int
    total_tracks: int
    unique_tracks: int
    total_duration_seconds: int
    unique_artists: int
    top_artists: list[tuple[str, int]]
    playlist_breakdown: list[tuple[str, int, int]]  # (title, track_count, total_duration_seconds)
