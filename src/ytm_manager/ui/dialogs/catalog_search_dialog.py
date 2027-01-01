"""Online YouTube Music catalog search dialog (yt.search) to add new tracks to playlists."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.domain.models import CatalogTrack, Playlist
from ytm_manager.i18n import tr
from ytm_manager.infrastructure.youtube.protocol import MusicProvider
from ytm_manager.ui.design.tokens import DesignTokens
from ytm_manager.ui.workers import BackgroundTaskManager

CATALOG_ROLE = Qt.ItemDataRole.UserRole + 1


class CatalogSearchDialog(QDialog):
    """Searches YouTube Music online catalog asynchronously and stages selected tracks to add."""

    def __init__(
        self,
        tokens: DesignTokens,
        provider: MusicProvider,
        playlists: list[Playlist],
        active_playlist_id: str | None = None,
        on_play_track: Callable[[CatalogTrack], None] | None = None,
        on_stop_track: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._provider = provider
        self._on_play_track = on_play_track
        self._on_stop_track = on_stop_track
        self._tasks = BackgroundTaskManager(self)
        self._results: list[CatalogTrack] = []
        self._editable_playlists = [pl for pl in playlists if pl.is_editable]

        self.selected_tracks: list[CatalogTrack] = []
        self.target_playlist_id: str | None = None
        self.skip_duplicates: bool = True

        self.setWindowTitle(tr("dialog.catalog.window_title"))
        self.setMinimumSize(tokens.px(820), tokens.px(580))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel(tr("dialog.catalog.heading"))
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        subtitle = QLabel(tr("dialog.catalog.subtitle"))
        subtitle.setObjectName("mutedText")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        # Search input + scope filter + search button
        search_row = QHBoxLayout()
        search_row.setSpacing(tokens.space_2)

        self._query_edit = QLineEdit()
        self._query_edit.setObjectName("searchField")
        self._query_edit.setPlaceholderText(tr("dialog.catalog.placeholder"))
        self._query_edit.setClearButtonEnabled(True)
        self._query_edit.returnPressed.connect(self._on_search)
        search_row.addWidget(self._query_edit, 1)

        self._scope_combo = QComboBox()
        self._scope_combo.addItem(tr("dialog.catalog.scope_songs"), "songs")
        self._scope_combo.addItem(tr("dialog.catalog.scope_videos"), "videos")
        self._scope_combo.addItem(tr("dialog.catalog.scope_all"), None)
        self._scope_combo.setMinimumWidth(tokens.px(120))
        search_row.addWidget(self._scope_combo)

        self._search_btn = QPushButton(tr("dialog.catalog.search_btn"))
        self._search_btn.setObjectName("primaryButton")
        self._search_btn.clicked.connect(self._on_search)
        search_row.addWidget(self._search_btn)
        layout.addLayout(search_row)

        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
        self._progress.setTextVisible(False)
        self._progress.setVisible(False)
        layout.addWidget(self._progress)

        self._status_lbl = QLabel(tr("dialog.catalog.hint"))
        self._status_lbl.setObjectName("mutedText")
        layout.addWidget(self._status_lbl)

        self._table = QTableWidget(0, 4)
        self._table.setObjectName("trackTable")
        self._table.setHorizontalHeaderLabels(
            [
                tr("table.col.title"),
                tr("table.col.artist"),
                tr("table.col.album"),
                tr("table.col.duration"),
            ]
        )
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setShowGrid(False)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(tokens.px(40))
        self._table.itemSelectionChanged.connect(self._update_add_button)
        self._table.doubleClicked.connect(self._on_double_click)

        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(1, tokens.px(190))
        self._table.setColumnWidth(2, tokens.px(170))
        self._table.setColumnWidth(3, tokens.px(70))
        layout.addWidget(self._table, 1)

        # Target playlist row
        target_row = QHBoxLayout()
        target_row.setSpacing(tokens.space_2)
        target_row.addWidget(QLabel(tr("dialog.catalog.target_label")))

        self._playlist_combo = QComboBox()
        self._playlist_combo.setMinimumWidth(tokens.px(240))
        selected_idx = 0
        for idx, pl in enumerate(self._editable_playlists):
            self._playlist_combo.addItem(
                tr("dialog.transfer.list_item", title=pl.title, count=pl.track_count),
                pl.playlist_id,
            )
            if pl.playlist_id == active_playlist_id:
                selected_idx = idx
        if self._editable_playlists:
            self._playlist_combo.setCurrentIndex(selected_idx)
        target_row.addWidget(self._playlist_combo, 1)

        self._skip_dupes_cb = QCheckBox(tr("dialog.transfer.skip_dupes"))
        self._skip_dupes_cb.setChecked(True)
        target_row.addWidget(self._skip_dupes_cb)
        layout.addLayout(target_row)

        # Footer
        footer = QHBoxLayout()
        footer.setSpacing(tokens.space_2)

        self._preview_btn = QPushButton(tr("dialog.catalog.preview_btn"))
        self._preview_btn.setObjectName("tonalButton")
        self._preview_btn.setEnabled(False)
        self._preview_btn.clicked.connect(self._on_double_click)
        footer.addWidget(self._preview_btn)

        self._stop_btn = QPushButton(tr("player.stop"))
        self._stop_btn.setObjectName("smallActionButton")
        self._stop_btn.setVisible(False)
        self._stop_btn.clicked.connect(self._on_stop_preview)
        footer.addWidget(self._stop_btn)

        footer.addStretch(1)

        close_btn = QPushButton(tr("common.close"))
        close_btn.clicked.connect(self.reject)
        footer.addWidget(close_btn)

        self._add_btn = QPushButton(tr("dialog.catalog.add_btn", count=0))
        self._add_btn.setObjectName("primaryButton")
        self._add_btn.setEnabled(False)
        self._add_btn.clicked.connect(self._on_confirm_add)
        footer.addWidget(self._add_btn)
        layout.addLayout(footer)

        self._query_edit.setFocus()

    def _on_search(self) -> None:
        query = self._query_edit.text().strip()
        if not query:
            return
        scope = self._scope_combo.currentData()
        self._search_btn.setEnabled(False)
        self._progress.setVisible(True)
        self._status_lbl.setText(tr("dialog.catalog.searching", query=query))

        self._tasks.submit(
            self._provider.search_catalog,
            args=(query, scope, 35),
            on_finished=self._on_search_finished,
            on_error=self._on_search_error,
        )

    def _on_search_finished(self, tracks: list[CatalogTrack]) -> None:
        self._search_btn.setEnabled(True)
        self._progress.setVisible(False)
        self._results = list(tracks)
        self._table.setRowCount(len(self._results))

        for row, track in enumerate(self._results):
            title_item = QTableWidgetItem(track.title)
            title_item.setData(CATALOG_ROLE, track)
            self._table.setItem(row, 0, title_item)
            self._table.setItem(row, 1, QTableWidgetItem(track.artists))
            self._table.setItem(row, 2, QTableWidgetItem(track.album or "—"))
            dur_item = QTableWidgetItem(track.duration or "—")
            dur_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(row, 3, dur_item)

        if self._results:
            self._status_lbl.setText(tr("dialog.catalog.results_count", count=len(self._results)))
        else:
            self._status_lbl.setText(tr("dialog.catalog.no_results"))
        self._update_add_button()

    def _on_search_error(self, error_msg: str) -> None:
        self._search_btn.setEnabled(True)
        self._progress.setVisible(False)
        self._status_lbl.setText(tr("dialog.catalog.error", error=error_msg))

    def _selected_catalog_tracks(self) -> list[CatalogTrack]:
        selected: list[CatalogTrack] = []
        for idx in self._table.selectionModel().selectedRows():
            item = self._table.item(idx.row(), 0)
            if item is not None:
                obj = item.data(CATALOG_ROLE)
                if isinstance(obj, CatalogTrack):
                    selected.append(obj)
        return selected

    def _update_add_button(self) -> None:
        count = len(self._selected_catalog_tracks())
        self._add_btn.setText(tr("dialog.catalog.add_btn", count=count))
        self._add_btn.setEnabled(count > 0 and len(self._editable_playlists) > 0)
        self._preview_btn.setEnabled(count >= 1 and self._on_play_track is not None)

    def _on_double_click(self) -> None:
        if self._on_play_track is None:
            return
        selected = self._selected_catalog_tracks()
        if selected:
            track = selected[0]
            self._on_play_track(track)
            self._status_lbl.setText(
                tr("dialog.catalog.playing_preview", title=track.title, artist=track.artists)
            )
            if self._on_stop_track is not None:
                self._stop_btn.setVisible(True)

    def _on_stop_preview(self) -> None:
        if self._on_stop_track is not None:
            self._on_stop_track()
        self._stop_btn.setVisible(False)

    def _on_confirm_add(self) -> None:
        tracks = self._selected_catalog_tracks()
        pid = self._playlist_combo.currentData()
        if not tracks or not pid:
            return
        self.selected_tracks = tracks
        self.target_playlist_id = str(pid)
        self.skip_duplicates = self._skip_dupes_cb.isChecked()
        self.accept()
