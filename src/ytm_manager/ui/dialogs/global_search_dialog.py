"""Cross-playlist Global Search dialog (Ctrl+Shift+F) with jump & bulk-remove actions."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.domain.models import GlobalSearchHit
from ytm_manager.i18n import tr
from ytm_manager.services.playlist_service import PlaylistService
from ytm_manager.ui.design.tokens import DesignTokens

HIT_ROLE = Qt.ItemDataRole.UserRole + 1


class GlobalSearchDialog(QDialog):
    """Searches all cached playlists simultaneously and allows jumping or bulk staging removals."""

    def __init__(
        self,
        tokens: DesignTokens,
        playlist_service: PlaylistService,
        on_play_hit: Callable[[GlobalSearchHit], None] | None = None,
        on_stop_track: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._service = playlist_service
        self._on_play_hit = on_play_hit
        self._on_stop_track = on_stop_track
        self._hits: list[GlobalSearchHit] = []

        self.jump_target: tuple[str, str] | None = None  # (playlist_id, row_id)
        self.remove_targets: list[tuple[str, str]] = []  # [(playlist_id, row_id), ...]

        self.setWindowTitle(tr("dialog.global_search.window_title"))
        self.setMinimumSize(tokens.px(780), tokens.px(540))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel(tr("dialog.global_search.heading"))
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        self._query_edit = QLineEdit()
        self._query_edit.setObjectName("searchField")
        self._query_edit.setPlaceholderText(tr("dialog.global_search.placeholder"))
        self._query_edit.setClearButtonEnabled(True)
        self._query_edit.textChanged.connect(self._run_search)
        layout.addWidget(self._query_edit)

        self._summary_lbl = QLabel(tr("dialog.global_search.hint"))
        self._summary_lbl.setObjectName("mutedText")
        layout.addWidget(self._summary_lbl)

        self._table = QTableWidget(0, 4)
        self._table.setObjectName("trackTable")
        self._table.setHorizontalHeaderLabels(
            [
                tr("table.col.title"),
                tr("table.col.artist"),
                tr("table.col.playlists"),
                tr("table.col.duration"),
            ]
        )
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setShowGrid(False)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(tokens.px(40))
        self._table.doubleClicked.connect(lambda _: self._on_play_selected())
        self._table.itemSelectionChanged.connect(self._update_buttons)

        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(1, tokens.px(180))
        self._table.setColumnWidth(2, tokens.px(190))
        self._table.setColumnWidth(3, tokens.px(70))
        layout.addWidget(self._table, 1)

        footer = QHBoxLayout()
        footer.setSpacing(tokens.space_2)

        self._remove_btn = QPushButton(tr("dialog.global_search.stage_remove", count=0))
        self._remove_btn.setObjectName("dangerTonalButton")
        self._remove_btn.setEnabled(False)
        self._remove_btn.clicked.connect(self._on_stage_remove)
        footer.addWidget(self._remove_btn)

        self._play_btn = QPushButton(tr("dialog.catalog.preview_btn"))
        self._play_btn.setObjectName("tonalButton")
        self._play_btn.setEnabled(False)
        self._play_btn.clicked.connect(self._on_play_selected)
        footer.addWidget(self._play_btn)

        self._stop_btn = QPushButton(tr("player.stop"))
        self._stop_btn.setObjectName("smallActionButton")
        self._stop_btn.setVisible(False)
        self._stop_btn.clicked.connect(self._on_stop_preview)
        footer.addWidget(self._stop_btn)

        footer.addStretch(1)

        close_btn = QPushButton(tr("common.close"))
        close_btn.clicked.connect(self.reject)
        footer.addWidget(close_btn)

        self._jump_btn = QPushButton(tr("dialog.global_search.jump"))
        self._jump_btn.setObjectName("primaryButton")
        self._jump_btn.setEnabled(False)
        self._jump_btn.clicked.connect(self._on_jump)
        footer.addWidget(self._jump_btn)
        layout.addLayout(footer)

        self._query_edit.setFocus()

    def _run_search(self, text: str) -> None:
        q = text.strip()
        if len(q) < 2:
            self._hits = []
            self._table.setRowCount(0)
            self._summary_lbl.setText(tr("dialog.global_search.hint"))
            self._update_buttons()
            return

        self._hits = self._service.search_all_tracks(q, limit=400)
        self._table.setRowCount(len(self._hits))
        for row, hit in enumerate(self._hits):
            t = hit.track
            item_title = QTableWidgetItem(t.title)
            item_title.setData(HIT_ROLE, hit)
            self._table.setItem(row, 0, item_title)
            self._table.setItem(row, 1, QTableWidgetItem(t.artists))
            self._table.setItem(row, 2, QTableWidgetItem(hit.playlist_title))
            dur_item = QTableWidgetItem(t.duration or "—")
            dur_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(row, 3, dur_item)

        playlists_found = len({h.track.playlist_id for h in self._hits})
        self._summary_lbl.setText(
            tr("dialog.global_search.summary", hits=len(self._hits), playlists=playlists_found)
        )
        self._update_buttons()

    def _selected_hits(self) -> list[GlobalSearchHit]:
        hits: list[GlobalSearchHit] = []
        for idx in self._table.selectionModel().selectedRows():
            item = self._table.item(idx.row(), 0)
            if item is not None:
                hit = item.data(HIT_ROLE)
                if isinstance(hit, GlobalSearchHit):
                    hits.append(hit)
        return hits

    def _update_buttons(self) -> None:
        selected = self._selected_hits()
        removable = [
            h for h in selected if h.playlist_editable or h.track.playlist_id == "LM"
        ]
        self._jump_btn.setEnabled(len(selected) >= 1)
        self._play_btn.setEnabled(len(selected) >= 1 and self._on_play_hit is not None)
        self._remove_btn.setEnabled(len(removable) >= 1)
        self._remove_btn.setText(tr("dialog.global_search.stage_remove", count=len(removable)))

    def _on_play_selected(self) -> None:
        if self._on_play_hit is None:
            return
        selected = self._selected_hits()
        if selected:
            hit = selected[0]
            self._on_play_hit(hit)
            self._summary_lbl.setText(
                tr(
                    "dialog.catalog.playing_preview",
                    title=hit.track.title,
                    artist=hit.track.artists,
                )
            )
            if self._on_stop_track is not None:
                self._stop_btn.setVisible(True)

    def _on_stop_preview(self) -> None:
        if self._on_stop_track is not None:
            self._on_stop_track()
        self._stop_btn.setVisible(False)

    def _on_jump(self) -> None:
        selected = self._selected_hits()
        if not selected:
            return
        first = selected[0]
        self.jump_target = (first.track.playlist_id, first.track.row_id)
        self.accept()

    def _on_stage_remove(self) -> None:
        selected = self._selected_hits()
        targets = [
            (h.track.playlist_id, h.track.row_id)
            for h in selected
            if h.playlist_editable or h.track.playlist_id == "LM"
        ]
        if targets:
            self.remove_targets = targets
            self.accept()
