"""Cross-playlist Global Search dialog (Ctrl+Shift+F) with jump & bulk-remove actions."""

from __future__ import annotations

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
from ytm_manager.services.playlist_service import PlaylistService
from ytm_manager.ui.design.tokens import DesignTokens
from ytm_manager.ui.i18n import get_language

HIT_ROLE = Qt.ItemDataRole.UserRole + 1


class GlobalSearchDialog(QDialog):
    """Searches all cached playlists simultaneously and allows jumping or bulk staging removals."""

    def __init__(
        self,
        tokens: DesignTokens,
        playlist_service: PlaylistService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._service = playlist_service
        self._hits: list[GlobalSearchHit] = []

        # Dialog outputs read by MainWindow on accept
        self.jump_target: tuple[str, str] | None = None  # (playlist_id, row_id)
        self.remove_targets: list[tuple[str, str]] = []  # [(playlist_id, row_id), ...]

        is_en = get_language().value == "en"
        self.setWindowTitle("Global Library Search" if is_en else "Пошук по всіх плейлистах")
        self.setMinimumSize(tokens.px(780), tokens.px(540))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel(
            "Search across all playlists" if is_en else "Глобальний пошук по бібліотеці"
        )
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        self._query_edit = QLineEdit()
        self._query_edit.setObjectName("searchField")
        self._query_edit.setPlaceholderText(
            "Type track title, artist, or album…"
            if is_en
            else "Введіть назву треку, виконавця або альбому…"
        )
        self._query_edit.setClearButtonEnabled(True)
        self._query_edit.textChanged.connect(self._run_search)
        layout.addWidget(self._query_edit)

        self._summary_lbl = QLabel(
            "Enter at least 2 characters to search."
            if is_en
            else "Введіть щонайменше 2 символи для пошуку по всій бібліотеці."
        )
        self._summary_lbl.setObjectName("mutedText")
        layout.addWidget(self._summary_lbl)

        self._table = QTableWidget(0, 4)
        self._table.setObjectName("trackTable")
        self._table.setHorizontalHeaderLabels(
            ["Title", "Artist", "Playlist", "Time"]
            if is_en
            else ["Назва", "Виконавець", "Плейлист", "Час"]
        )
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setShowGrid(False)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(tokens.px(40))
        self._table.doubleClicked.connect(lambda _: self._on_jump())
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

        self._remove_btn = QPushButton(
            "Stage removal (0)" if is_en else "У чергу видалення (0)"
        )
        self._remove_btn.setObjectName("dangerTonalButton")
        self._remove_btn.setEnabled(False)
        self._remove_btn.clicked.connect(self._on_stage_remove)
        footer.addWidget(self._remove_btn)

        footer.addStretch(1)

        close_btn = QPushButton("Close" if is_en else "Закрити")
        close_btn.clicked.connect(self.reject)
        footer.addWidget(close_btn)

        self._jump_btn = QPushButton("Go to track" if is_en else "Перейти до треку")
        self._jump_btn.setObjectName("primaryButton")
        self._jump_btn.setEnabled(False)
        self._jump_btn.clicked.connect(self._on_jump)
        footer.addWidget(self._jump_btn)
        layout.addLayout(footer)

        self._query_edit.setFocus()

    def _run_search(self, text: str) -> None:
        q = text.strip()
        is_en = get_language().value == "en"
        if len(q) < 2:
            self._hits = []
            self._table.setRowCount(0)
            self._summary_lbl.setText(
                "Enter at least 2 characters to search."
                if is_en
                else "Введіть щонайменше 2 символи для пошуку."
            )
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
            f"Found {len(self._hits)} matches across {playlists_found} playlists."
            if is_en
            else f"Знайдено збігів: {len(self._hits)} у {playlists_found} плейлистах."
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
        is_en = get_language().value == "en"
        self._jump_btn.setEnabled(len(selected) >= 1)
        self._remove_btn.setEnabled(len(removable) >= 1)
        self._remove_btn.setText(
            f"Stage removal ({len(removable)})"
            if is_en
            else f"У чергу видалення ({len(removable)})"
        )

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
