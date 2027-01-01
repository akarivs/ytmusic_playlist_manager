"""High-performance QAbstractTableModel and filter proxy for playlist tracks."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
)
from PySide6.QtGui import QColor, QFont

from ytm_manager.domain.models import PlaylistTrack, TrackSyncState
from ytm_manager.ui.design.tokens import DesignTokens
from ytm_manager.ui.i18n import tr

TRACK_ROLE = Qt.ItemDataRole.UserRole + 1
ROW_ID_ROLE = Qt.ItemDataRole.UserRole + 2
SYNC_STATE_ROLE = Qt.ItemDataRole.UserRole + 3
SORT_VALUE_ROLE = Qt.ItemDataRole.UserRole + 4
MEMBERSHIP_ROLE = Qt.ItemDataRole.UserRole + 5

_STATUS_KEY_MAP: dict[TrackSyncState, str] = {
    TrackSyncState.SYNCED: "st_synced",
    TrackSyncState.PENDING_ADD: "st_pending_add",
    TrackSyncState.PENDING_REMOVE: "st_pending_remove",
    TrackSyncState.SYNCING: "st_syncing",
    TrackSyncState.FAILED: "st_failed",
}


def status_label(state: TrackSyncState) -> str:
    """Return translated label for a TrackSyncState."""
    return tr(_STATUS_KEY_MAP.get(state, "st_synced"))


class TrackTableModel(QAbstractTableModel):
    """Table model displaying tracks with live local/server sync states."""

    COLUMN_KEYS = (
        "col_index",
        "col_title",
        "col_artist",
        "col_album",
        "col_playlists",
        "col_duration",
        "col_status",
    )
    COL_INDEX = 0
    COL_TITLE = 1
    COL_ARTIST = 2
    COL_ALBUM = 3
    COL_PLAYLISTS = 4
    COL_DURATION = 5
    COL_STATUS = 6

    def __init__(self, tokens: DesignTokens, parent: Any = None) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._tracks: list[PlaylistTrack] = []
        self._memberships: dict[str, list[str]] = {}

    def retranslate(self) -> None:
        """Notify views to refresh translated headers and status labels."""
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(self.COLUMN_KEYS) - 1)
        if self._tracks:
            top_left = self.index(0, 0)
            bottom_right = self.index(len(self._tracks) - 1, len(self.COLUMN_KEYS) - 1)
            self.dataChanged.emit(top_left, bottom_right)

    def set_tokens(self, tokens: DesignTokens) -> None:
        self._tokens = tokens
        if self._tracks:
            top_left = self.index(0, 0)
            bottom_right = self.index(len(self._tracks) - 1, len(self.COLUMN_KEYS) - 1)
            self.dataChanged.emit(top_left, bottom_right)

    def set_tracks(
        self,
        tracks: list[PlaylistTrack],
        memberships: dict[str, list[str]] | None = None,
    ) -> None:
        self.beginResetModel()
        self._tracks = list(tracks)
        self._memberships = dict(memberships) if memberships is not None else {}
        self.endResetModel()

    def track_at(self, row: int) -> PlaylistTrack | None:
        if 0 <= row < len(self._tracks):
            return self._tracks[row]
        return None

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._tracks)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self.COLUMN_KEYS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole and 0 <= section < len(self.COLUMN_KEYS):
                return tr(self.COLUMN_KEYS[section])
            if role == Qt.ItemDataRole.ToolTipRole and section == self.COL_INDEX:
                return (
                    "Порядковий номер треку в плейлисті YouTube Music. "
                    "Клікніть, щоб перемкнути прямий / зворотний порядок."
                )
            if role == Qt.ItemDataRole.TextAlignmentRole:
                if section == self.COL_DURATION:
                    return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                # Left-align '#' header so Qt's right-side sort arrow never overlaps '#'
                return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        return None

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._tracks):
            return None

        track = self._tracks[row]
        col = index.column()

        if role == TRACK_ROLE:
            return track
        if role == ROW_ID_ROLE:
            return track.row_id
        if role == SYNC_STATE_ROLE:
            return track.sync_state
        if role == MEMBERSHIP_ROLE:
            return self._memberships.get(track.video_id, [])

        if role == SORT_VALUE_ROLE:
            if col == self.COL_INDEX:
                return track.position
            if col == self.COL_TITLE:
                return track.title.lower()
            if col == self.COL_ARTIST:
                return track.artists.lower()
            if col == self.COL_ALBUM:
                return track.album.lower()
            if col == self.COL_PLAYLISTS:
                pls = self._memberships.get(track.video_id, [])
                return (0, "") if not pls else (1, ", ".join(pls).lower())
            if col == self.COL_DURATION:
                return track.duration_seconds
            if col == self.COL_STATUS:
                return track.sync_state.value
            return ""

        if role == Qt.ItemDataRole.DisplayRole:
            if col == self.COL_INDEX:
                return str(track.position + 1)
            if col == self.COL_TITLE:
                return track.title
            if col == self.COL_ARTIST:
                return track.artists
            if col == self.COL_ALBUM:
                return track.album or "—"
            if col == self.COL_PLAYLISTS:
                pls = self._memberships.get(track.video_id, [])
                if not pls:
                    return tr("no_playlist_badge")
                if len(pls) <= 2:
                    return ", ".join(pls)
                return f"{pls[0]}, {pls[1]} (+{len(pls) - 2})"
            if col == self.COL_DURATION:
                return track.duration or "—"
            if col == self.COL_STATUS:
                return status_label(track.sync_state)

        if role == Qt.ItemDataRole.ToolTipRole:
            if col == self.COL_PLAYLISTS:
                pls = self._memberships.get(track.video_id, [])
                if not pls:
                    return "Цей трек ще не додано до жодного іншого плейлиста."
                return "Є в плейлистах:\n• " + "\n• ".join(pls)
            if track.last_error:
                return f"Помилка сервера: {track.last_error}"
            if track.sync_state == TrackSyncState.PENDING_REMOVE:
                return (
                    "Позначено для видалення. Натисніть «Синхронізувати» "
                    "для підтвердження на сервері."
                )
            if track.sync_state == TrackSyncState.PENDING_ADD:
                return "Локально додано. Очікує відправки на сервер YouTube Music."
            if not track.is_available:
                return "Трек позначено як недоступний на YouTube Music."
            return f"{track.title} — {track.artists}"

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col in (self.COL_INDEX, self.COL_DURATION):
                return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        if role == Qt.ItemDataRole.FontRole:
            font = QFont()
            if col == self.COL_TITLE:
                font.setPointSizeF(self._tokens.typography.body_large)
                font.setWeight(QFont.Weight.Medium)
            else:
                font.setPointSizeF(self._tokens.typography.body_medium)
            if track.sync_state == TrackSyncState.PENDING_REMOVE and col in (
                self.COL_TITLE,
                self.COL_ARTIST,
                self.COL_ALBUM,
            ):
                font.setStrikeOut(True)
            return font

        if role == Qt.ItemDataRole.ForegroundRole:
            c = self._tokens.colors
            if track.sync_state == TrackSyncState.PENDING_REMOVE:
                return QColor(c.on_surface_variant)
            if col == self.COL_TITLE:
                return QColor(c.on_surface if track.is_available else c.on_surface_variant)
            if col in (self.COL_INDEX, self.COL_ARTIST, self.COL_ALBUM, self.COL_DURATION):
                return QColor(c.on_surface_variant)

        return None


class TrackFilterProxyModel(QSortFilterProxyModel):
    """Filters tracks by text query and synchronization status."""

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self._query = ""
        self._state_filter = "all"  # all | pending | failed | synced
        self.setSortRole(SORT_VALUE_ROLE)
        self.setDynamicSortFilter(True)

    def set_search_query(self, query: str) -> None:
        normalized = query.strip().lower()
        if normalized != self._query:
            if hasattr(self, "beginFilterChange"):
                self.beginFilterChange()
                self._query = normalized
                self.endFilterChange(QSortFilterProxyModel.Direction.Rows)
            else:
                self._query = normalized
                self.invalidateFilter()

    def set_state_filter(self, state_filter: str) -> None:
        if state_filter != self._state_filter:
            if hasattr(self, "beginFilterChange"):
                self.beginFilterChange()
                self._state_filter = state_filter
                self.endFilterChange(QSortFilterProxyModel.Direction.Rows)
            else:
                self._state_filter = state_filter
                self.invalidateFilter()

    def filterAcceptsRow(
        self,
        source_row: int,
        source_parent: QModelIndex | QPersistentModelIndex,
    ) -> bool:
        model = self.sourceModel()
        if model is None:
            return True
        idx = model.index(source_row, 0, source_parent)
        track: PlaylistTrack | None = model.data(idx, TRACK_ROLE)
        if track is None:
            return True

        if self._state_filter == "pending" and track.sync_state not in (
            TrackSyncState.PENDING_ADD,
            TrackSyncState.PENDING_REMOVE,
            TrackSyncState.SYNCING,
        ):
            return False
        if (
            (self._state_filter == "failed" and track.sync_state != TrackSyncState.FAILED)
            or (self._state_filter == "synced" and track.sync_state != TrackSyncState.SYNCED)
        ):
            return False

        if self._state_filter == "unavailable" and track.is_available:
            return False

        if self._state_filter in ("unassigned", "assigned"):
            memberships = model.data(idx, MEMBERSHIP_ROLE) or []
            has_playlist = len(memberships) > 0
            if self._state_filter == "unassigned" and has_playlist:
                return False
            if self._state_filter == "assigned" and not has_playlist:
                return False

        if self._query:
            haystack = f"{track.title} {track.artists} {track.album}".lower()
            if self._query not in haystack:
                return False

        return True
