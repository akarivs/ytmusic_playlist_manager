"""Factual playlist & full-library statistics dialog (duration, artists, distribution)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.domain.models import LibraryStats, PlaylistStats
from ytm_manager.i18n import tr
from ytm_manager.ui.design.tokens import DesignTokens


def format_duration_human(total_seconds: int) -> str:
    """Format total duration in seconds as localized hours and minutes (e.g. '142h 18m')."""
    secs = max(0, int(total_seconds))
    hours = secs // 3600
    minutes = (secs % 3600) // 60
    if hours > 0:
        return tr("stats.duration_hm", hours=hours, minutes=minutes)
    if minutes > 0:
        return tr("stats.duration_m", minutes=minutes)
    return tr("stats.duration_s", seconds=secs)


def _build_metric_tile(tokens: DesignTokens, label: str, value: str) -> QFrame:
    tile = QFrame()
    tile.setObjectName("opCard")
    v = QVBoxLayout(tile)
    v.setContentsMargins(tokens.space_3, tokens.space_3, tokens.space_3, tokens.space_3)
    v.setSpacing(tokens.space_1)

    lbl = QLabel(label)
    lbl.setObjectName("captionText")
    v.addWidget(lbl)

    val = QLabel(value)
    val.setObjectName("sectionTitle")
    v.addWidget(val)
    return tile


class StatisticsDialog(QDialog):
    """Presents clean factual statistics for the active playlist and the whole cached library."""

    def __init__(
        self,
        tokens: DesignTokens,
        playlist_stats: PlaylistStats | None,
        library_stats: LibraryStats,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self.selected_artist: str | None = None

        self.setWindowTitle(tr("dialog.stats.window_title"))
        self.setMinimumSize(tokens.px(700), tokens.px(560))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel(tr("dialog.stats.heading"))
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        tabs = QTabWidget()
        if playlist_stats is not None:
            tabs.addTab(
                self._build_playlist_tab(playlist_stats),
                tr("dialog.stats.tab_playlist", title=playlist_stats.playlist_title),
            )
        tabs.addTab(
            self._build_library_tab(library_stats),
            tr("dialog.stats.tab_library"),
        )
        layout.addWidget(tabs, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        close_btn = QPushButton(tr("common.close"))
        close_btn.setObjectName("primaryButton")
        close_btn.clicked.connect(self.reject)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

    def _build_playlist_tab(self, stats: PlaylistStats) -> QWidget:
        t = self._tokens
        tab = QWidget()
        v = QVBoxLayout(tab)
        v.setContentsMargins(0, t.space_3, 0, 0)
        v.setSpacing(t.space_3)

        metrics = QHBoxLayout()
        metrics.setSpacing(t.space_2)
        metrics.addWidget(_build_metric_tile(t, tr("stats.metric_tracks"), str(stats.track_count)))
        metrics.addWidget(
            _build_metric_tile(
                t, tr("stats.metric_duration"), format_duration_human(stats.total_duration_seconds)
            )
        )
        metrics.addWidget(
            _build_metric_tile(t, tr("stats.metric_artists"), str(stats.unique_artists))
        )
        issues = f"{stats.duplicate_count} / {stats.unavailable_count}"
        metrics.addWidget(_build_metric_tile(t, tr("stats.metric_issues"), issues))
        v.addLayout(metrics)

        if stats.longest_track is not None:
            longest_txt = tr(
                "dialog.stats.longest_track",
                title=stats.longest_track.title,
                artist=stats.longest_track.artists,
                duration=stats.longest_track.duration,
                avg=format_duration_human(stats.avg_duration_seconds),
            )
            lbl_long = QLabel(longest_txt)
            lbl_long.setObjectName("mutedText")
            lbl_long.setWordWrap(True)
            v.addWidget(lbl_long)

        top_lbl = QLabel(tr("dialog.stats.top_artists"))
        top_lbl.setObjectName("captionText")
        v.addWidget(top_lbl)

        table = self._build_artists_table(stats.top_artists, stats.track_count)
        table.doubleClicked.connect(lambda _: self._on_pick_artist(table))
        v.addWidget(table, 1)

        hint = QLabel(tr("dialog.stats.artist_dblclick_hint"))
        hint.setObjectName("captionText")
        v.addWidget(hint)
        return tab

    def _build_library_tab(self, stats: LibraryStats) -> QWidget:
        t = self._tokens
        tab = QWidget()
        v = QVBoxLayout(tab)
        v.setContentsMargins(0, t.space_3, 0, 0)
        v.setSpacing(t.space_3)

        metrics = QHBoxLayout()
        metrics.setSpacing(t.space_2)
        metrics.addWidget(
            _build_metric_tile(t, tr("stats.metric_playlists"), str(stats.playlist_count))
        )
        metrics.addWidget(
            _build_metric_tile(
                t,
                tr("stats.metric_unique_tracks"),
                f"{stats.unique_tracks} ({stats.total_tracks})",
            )
        )
        metrics.addWidget(
            _build_metric_tile(
                t, tr("stats.metric_duration"), format_duration_human(stats.total_duration_seconds)
            )
        )
        metrics.addWidget(
            _build_metric_tile(t, tr("stats.metric_artists"), str(stats.unique_artists))
        )
        v.addLayout(metrics)

        dist_lbl = QLabel(tr("dialog.stats.playlist_distribution"))
        dist_lbl.setObjectName("captionText")
        v.addWidget(dist_lbl)

        dist_table = QTableWidget(len(stats.playlist_breakdown), 4)
        dist_table.setObjectName("trackTable")
        dist_table.setHorizontalHeaderLabels(
            [
                tr("table.col.playlists"),
                tr("dialog.artists.col_count"),
                tr("stats.metric_duration"),
                tr("dialog.stats.col_share"),
            ]
        )
        dist_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        dist_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        dist_table.setShowGrid(False)
        dist_table.verticalHeader().setVisible(False)
        dist_table.verticalHeader().setDefaultSectionSize(t.px(34))

        hdr = dist_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        dist_table.setColumnWidth(1, t.px(90))
        dist_table.setColumnWidth(2, t.px(120))
        dist_table.setColumnWidth(3, t.px(76))

        total_tracks = max(1, stats.total_tracks)
        for row, (title, count, secs) in enumerate(stats.playlist_breakdown):
            dist_table.setItem(row, 0, QTableWidgetItem(title))
            cnt_item = QTableWidgetItem(str(count))
            cnt_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            dist_table.setItem(row, 1, cnt_item)
            dur_item = QTableWidgetItem(format_duration_human(secs))
            dur_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            dist_table.setItem(row, 2, dur_item)
            pct_item = QTableWidgetItem(f"{(count / total_tracks) * 100:.1f}%")
            pct_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            dist_table.setItem(row, 3, pct_item)

        v.addWidget(dist_table, 1)

        top_lbl = QLabel(tr("dialog.stats.top_artists_library"))
        top_lbl.setObjectName("captionText")
        v.addWidget(top_lbl)

        top_table = self._build_artists_table(stats.top_artists, stats.total_tracks)
        v.addWidget(top_table, 1)
        return tab

    def _build_artists_table(
        self,
        top_artists: list[tuple[str, int]],
        total_tracks: int,
    ) -> QTableWidget:
        t = self._tokens
        table = QTableWidget(len(top_artists), 3)
        table.setObjectName("trackTable")
        table.setHorizontalHeaderLabels(
            [
                tr("dialog.artists.col_artist"),
                tr("dialog.artists.col_count"),
                tr("dialog.stats.col_share"),
            ]
        )
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setShowGrid(False)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(t.px(34))

        hdr = table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        table.setColumnWidth(1, t.px(90))
        table.setColumnWidth(2, t.px(76))

        denom = max(1, total_tracks)
        for row, (artist, count) in enumerate(top_artists):
            item_a = QTableWidgetItem(artist)
            item_a.setData(Qt.ItemDataRole.UserRole, artist)
            table.setItem(row, 0, item_a)
            item_c = QTableWidgetItem(str(count))
            item_c.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(row, 1, item_c)
            item_p = QTableWidgetItem(f"{(count / denom) * 100:.1f}%")
            item_p.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(row, 2, item_p)
        return table

    def _on_pick_artist(self, table: QTableWidget) -> None:
        row = table.currentRow()
        if row < 0:
            return
        item = table.item(row, 0)
        if item is not None:
            self.selected_artist = str(item.data(Qt.ItemDataRole.UserRole) or "")
            if self.selected_artist:
                self.accept()
