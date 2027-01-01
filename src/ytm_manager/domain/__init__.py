"""Core domain models and exceptions (zero UI or framework dependencies)."""

from ytm_manager.domain.exceptions import (
    AuthError,
    ProviderError,
    SessionExpiredError,
    StorageError,
    SyncError,
    YtmManagerError,
)
from ytm_manager.domain.models import (
    GlobalSearchHit,
    OperationStatus,
    OperationType,
    Playlist,
    PlaylistSortMode,
    PlaylistTrack,
    SyncOperation,
    SyncSummary,
    TrackSyncState,
)

__all__ = [
    "AuthError",
    "GlobalSearchHit",
    "OperationStatus",
    "OperationType",
    "Playlist",
    "PlaylistSortMode",
    "PlaylistTrack",
    "ProviderError",
    "SessionExpiredError",
    "StorageError",
    "SyncError",
    "SyncOperation",
    "SyncSummary",
    "TrackSyncState",
    "YtmManagerError",
]
