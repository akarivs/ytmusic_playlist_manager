"""Review dialog for identifying Russian-origin tracks and managing custom allow/block rules."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.domain.models import PlaylistTrack, TrackSyncState
from ytm_manager.domain.ru_filter import (
    RuFilterRules,
    RuMatch,
    RuMatchConfidence,
    save_ru_rules,
    scan_tracks_for_ru,
)
from ytm_manager.i18n import tr
from ytm_manager.ui.design.tokens import DesignTokens
from ytm_manager.ui.widgets.checkable_list import CheckableListWidget

MATCH_OBJ_ROLE = Qt.ItemDataRole.UserRole + 1


class RuFilterDialog(QDialog):
    """Presents flagged tracks with transparent match reasons and a full rules editor tab."""

    def __init__(
        self,
        tokens: DesignTokens,
        playlist_title: str,
        tracks: list[PlaylistTrack],
        rules: RuFilterRules,
        rules_path: Path,
        is_editable: bool = True,
        is_liked: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._playlist_title = playlist_title
        self._tracks = [t for t in tracks if t.sync_state != TrackSyncState.PENDING_REMOVE]
        self._rules = rules
        self._rules_path = rules_path
        self._is_editable = is_editable
        self._is_liked = is_liked
        self._can_stage_remove = is_editable or is_liked
        self._matches: list[RuMatch] = []
        self.selected_row_ids: list[str] = []

        self.setWindowTitle(tr("dialog.ru.window_title"))
        self.setMinimumSize(tokens.px(740), tokens.px(580))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        self._heading = QLabel()
        self._heading.setObjectName("sectionTitle")
        layout.addWidget(self._heading)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_scanner_tab(), "")
        self._tabs.addTab(self._build_rules_tab(), "")
        layout.addWidget(self._tabs, 1)

        footer = QHBoxLayout()
        footer.setSpacing(tokens.space_2)

        self._whitelist_btn = QPushButton()
        self._whitelist_btn.setObjectName("smallActionButton")
        self._whitelist_btn.setToolTip(tr("dialog.ru.whitelist_tip"))
        self._whitelist_btn.clicked.connect(lambda: self._on_whitelist_selected(True))
        footer.addWidget(self._whitelist_btn)

        footer.addStretch(1)

        cancel_btn = QPushButton(tr("common.close"))
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        self._confirm_btn = QPushButton()
        self._confirm_btn.setObjectName(
            "dangerTonalButton" if self._can_stage_remove else "primaryButton"
        )
        self._confirm_btn.clicked.connect(self._on_confirm)
        footer.addWidget(self._confirm_btn)
        layout.addLayout(footer)

        self._tabs.currentChanged.connect(self._on_tab_changed)
        self._rescan()
        self._refresh_rules_lists()

    def _build_scanner_tab(self) -> QWidget:
        t = self._tokens
        tab = QWidget()
        v = QVBoxLayout(tab)
        v.setContentsMargins(0, t.space_3, 0, 0)
        v.setSpacing(t.space_3)

        self._subtitle = QLabel()
        self._subtitle.setObjectName("mutedText")
        self._subtitle.setWordWrap(True)
        v.addWidget(self._subtitle)

        tools_row = QHBoxLayout()
        tools_row.setSpacing(t.space_2)

        btn_high = QPushButton(tr("dialog.ru.high_only"))
        btn_high.setObjectName("smallActionButton")
        btn_high.clicked.connect(self._check_high_only)
        tools_row.addWidget(btn_high)

        btn_all = QPushButton(tr("dialog.ru.check_all"))
        btn_all.setObjectName("smallActionButton")
        btn_all.clicked.connect(lambda: self._set_all_checked(True))
        tools_row.addWidget(btn_all)

        btn_none = QPushButton(tr("dialog.ru.uncheck_all"))
        btn_none.setObjectName("smallActionButton")
        btn_none.clicked.connect(lambda: self._set_all_checked(False))
        tools_row.addWidget(btn_none)

        tools_row.addStretch(1)

        btn_add_block = QPushButton(tr("dialog.ru.block_artist_btn"))
        btn_add_block.setObjectName("textButton")
        btn_add_block.clicked.connect(self._on_add_blocked_artist)
        tools_row.addWidget(btn_add_block)
        v.addLayout(tools_row)

        self._list = CheckableListWidget(t, toggle_on_row_click=False)
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._list.customContextMenuRequested.connect(self._on_context_menu)
        self._list.itemChanged.connect(self._update_buttons)
        self._list.itemSelectionChanged.connect(self._update_buttons)
        v.addWidget(self._list, 1)
        return tab

    def _build_rules_tab(self) -> QWidget:
        t = self._tokens
        tab = QWidget()
        v = QVBoxLayout(tab)
        v.setContentsMargins(0, t.space_3, 0, 0)
        v.setSpacing(t.space_3)

        intro = QLabel(tr("dialog.ru.rules_intro"))
        intro.setObjectName("mutedText")
        intro.setWordWrap(True)
        v.addWidget(intro)

        columns = QHBoxLayout()
        columns.setSpacing(t.space_3)

        # Column 1: Allowed artists (whitelist)
        allow_col = QVBoxLayout()
        allow_col.setSpacing(t.space_2)
        allow_hdr = QHBoxLayout()
        self._allow_artists_lbl = QLabel()
        self._allow_artists_lbl.setObjectName("captionText")
        allow_hdr.addWidget(self._allow_artists_lbl)
        allow_hdr.addStretch(1)
        add_allow_btn = QPushButton(tr("dialog.ru.rules_add_btn"))
        add_allow_btn.setObjectName("textButton")
        add_allow_btn.clicked.connect(self._on_add_allowed_artist)
        allow_hdr.addWidget(add_allow_btn)
        allow_col.addLayout(allow_hdr)

        self._allowed_artists_list = QListWidget()
        self._allowed_artists_list.setObjectName("playlistList")
        self._allowed_artists_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        allow_col.addWidget(self._allowed_artists_list, 1)

        rem_allow_btn = QPushButton(tr("dialog.ru.rules_remove_selected"))
        rem_allow_btn.setObjectName("smallActionButton")
        rem_allow_btn.clicked.connect(self._on_remove_allowed_artists)
        allow_col.addWidget(rem_allow_btn)
        columns.addLayout(allow_col, 1)

        # Column 2: Blocked artists (blocklist)
        block_col = QVBoxLayout()
        block_col.setSpacing(t.space_2)
        block_hdr = QHBoxLayout()
        self._block_artists_lbl = QLabel()
        self._block_artists_lbl.setObjectName("captionText")
        block_hdr.addWidget(self._block_artists_lbl)
        block_hdr.addStretch(1)
        add_block_btn = QPushButton(tr("dialog.ru.rules_add_btn"))
        add_block_btn.setObjectName("textButton")
        add_block_btn.clicked.connect(self._on_add_blocked_artist)
        block_hdr.addWidget(add_block_btn)
        block_col.addLayout(block_hdr)

        self._blocked_artists_list = QListWidget()
        self._blocked_artists_list.setObjectName("playlistList")
        self._blocked_artists_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        block_col.addWidget(self._blocked_artists_list, 1)

        rem_block_btn = QPushButton(tr("dialog.ru.rules_remove_selected"))
        rem_block_btn.setObjectName("smallActionButton")
        rem_block_btn.clicked.connect(self._on_remove_blocked_artists)
        block_col.addWidget(rem_block_btn)
        columns.addLayout(block_col, 1)

        v.addLayout(columns, 1)

        # Bottom section: Whitelisted individual tracks
        tracks_hdr = QHBoxLayout()
        self._allow_tracks_lbl = QLabel()
        self._allow_tracks_lbl.setObjectName("captionText")
        tracks_hdr.addWidget(self._allow_tracks_lbl)
        tracks_hdr.addStretch(1)
        rem_tracks_btn = QPushButton(tr("dialog.ru.rules_remove_selected"))
        rem_tracks_btn.setObjectName("smallActionButton")
        rem_tracks_btn.clicked.connect(self._on_remove_allowed_tracks)
        tracks_hdr.addWidget(rem_tracks_btn)
        v.addLayout(tracks_hdr)

        self._allowed_tracks_list = QListWidget()
        self._allowed_tracks_list.setObjectName("playlistList")
        self._allowed_tracks_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self._allowed_tracks_list.setMaximumHeight(t.px(130))
        v.addWidget(self._allowed_tracks_list)
        return tab

    def _on_tab_changed(self, idx: int) -> None:
        is_scanner = idx == 0
        self._whitelist_btn.setVisible(is_scanner)
        self._confirm_btn.setVisible(is_scanner)

    def _refresh_rules_lists(self) -> None:
        total_rules = (
            len(self._rules.allowed_artists)
            + len(self._rules.blocked_artists)
            + len(self._rules.allowed_video_ids)
        )
        self._tabs.setTabText(1, tr("dialog.ru.tab_rules", count=total_rules))

        self._allow_artists_lbl.setText(
            tr("dialog.ru.rules_allowed_artists", count=len(self._rules.allowed_artists))
        )
        self._block_artists_lbl.setText(
            tr("dialog.ru.rules_blocked_artists", count=len(self._rules.blocked_artists))
        )
        self._allow_tracks_lbl.setText(
            tr("dialog.ru.rules_allowed_tracks", count=len(self._rules.allowed_video_ids))
        )

        self._allowed_artists_list.clear()
        for artist in sorted(self._rules.allowed_artists):
            item = QListWidgetItem(artist)
            item.setData(Qt.ItemDataRole.UserRole, artist)
            self._allowed_artists_list.addItem(item)

        self._blocked_artists_list.clear()
        for artist in sorted(self._rules.blocked_artists):
            item = QListWidgetItem(artist)
            item.setData(Qt.ItemDataRole.UserRole, artist)
            self._blocked_artists_list.addItem(item)

        self._allowed_tracks_list.clear()
        for vid in sorted(self._rules.allowed_video_ids):
            label = self._rules.allowed_video_labels.get(vid)
            display = f"{label} ({vid})" if label else vid
            item = QListWidgetItem(display)
            item.setData(Qt.ItemDataRole.UserRole, vid)
            self._allowed_tracks_list.addItem(item)

    def _rescan(self, keep_row: int = 0) -> None:
        self._matches = scan_tracks_for_ru(self._tracks, self._rules)
        high_cnt = sum(1 for m in self._matches if m.confidence == RuMatchConfidence.HIGH)
        med_cnt = len(self._matches) - high_cnt

        self._heading.setText(
            tr("dialog.ru.heading", playlist=self._playlist_title, count=len(self._matches))
        )
        self._tabs.setTabText(0, tr("dialog.ru.tab_scanner", count=len(self._matches)))

        if not self._matches:
            self._subtitle.setText(tr("dialog.ru.none"))
        else:
            if self._is_liked:
                note_key = "dialog.ru.note_liked"
            elif self._is_editable:
                note_key = "dialog.ru.note_editable"
            else:
                note_key = "dialog.ru.note_readonly"
            self._subtitle.setText(
                tr("dialog.ru.summary", high=high_cnt, medium=med_cnt, note=tr(note_key))
            )

        self._list.blockSignals(True)
        self._list.clear()
        for match in self._matches:
            t = match.track
            tag = tr(
                "dialog.ru.tag_high"
                if match.confidence == RuMatchConfidence.HIGH
                else "dialog.ru.tag_review"
            )
            text = f"#{t.position + 1}  {t.title} — {t.artists}  [{tag}: {match.reason}]"
            item = QListWidgetItem(text)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            checked = match.confidence == RuMatchConfidence.HIGH
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, t.row_id)
            item.setData(MATCH_OBJ_ROLE, match)
            self._list.addItem(item)

        if self._list.count() > 0:
            target_row = max(0, min(keep_row, self._list.count() - 1))
            self._list.setCurrentRow(target_row)
            self._list.item(target_row).setSelected(True)
        self._list.blockSignals(False)

        self._update_buttons()

    def _checked_row_ids(self) -> list[str]:
        ids: list[str] = []
        for idx in range(self._list.count()):
            item = self._list.item(idx)
            if item.checkState() == Qt.CheckState.Checked:
                ids.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return ids

    def _highlighted_items(self) -> list[QListWidgetItem]:
        selected = self._list.selectedItems()
        if selected:
            return selected
        current = self._list.currentItem()
        return [current] if current is not None else []

    def _update_buttons(self) -> None:
        checked_cnt = len(self._checked_row_ids())
        if self._is_liked:
            confirm_key = "dialog.ru.confirm_unlike"
        elif self._is_editable:
            confirm_key = "dialog.ru.confirm_remove"
        else:
            confirm_key = "dialog.ru.confirm_select"
        self._confirm_btn.setText(tr(confirm_key, count=checked_cnt))
        self._confirm_btn.setEnabled(checked_cnt > 0)

        highlighted = self._highlighted_items()
        if highlighted:
            self._whitelist_btn.setText(tr("dialog.ru.whitelist_count", count=len(highlighted)))
        else:
            self._whitelist_btn.setText(tr("dialog.ru.whitelist_empty"))
        self._whitelist_btn.setEnabled(len(highlighted) > 0)

    def _check_high_only(self) -> None:
        self._list.blockSignals(True)
        for idx in range(self._list.count()):
            item = self._list.item(idx)
            match: RuMatch | None = item.data(MATCH_OBJ_ROLE)
            is_high = match is not None and match.confidence == RuMatchConfidence.HIGH
            item.setCheckState(Qt.CheckState.Checked if is_high else Qt.CheckState.Unchecked)
        self._list.blockSignals(False)
        self._update_buttons()

    def _set_all_checked(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self._list.blockSignals(True)
        for idx in range(self._list.count()):
            self._list.item(idx).setCheckState(state)
        self._list.blockSignals(False)
        self._update_buttons()

    def _on_whitelist_selected(self, include_artists: bool = True) -> None:
        items = self._highlighted_items()
        if not items:
            return
        keep_row = self._list.row(items[0])
        changed = False
        for item in items:
            match: RuMatch | None = item.data(MATCH_OBJ_ROLE)
            if match is None:
                continue
            self._rules.add_allowed_track(match.track, include_artists=include_artists)
            changed = True
        if changed:
            save_ru_rules(self._rules, self._rules_path)
            self._rescan(keep_row=keep_row)
            self._refresh_rules_lists()

    def _on_context_menu(self, pos: QPoint) -> None:
        item = self._list.itemAt(pos)
        if item is None:
            return
        if not item.isSelected():
            self._list.clearSelection()
            item.setSelected(True)
            self._list.setCurrentItem(item)

        menu = QMenu(self)
        act_both = QAction(tr("dialog.ru.ctx_both"), self)
        act_both.triggered.connect(lambda: self._on_whitelist_selected(include_artists=True))
        menu.addAction(act_both)

        act_track_only = QAction(tr("dialog.ru.ctx_track_only"), self)
        act_track_only.triggered.connect(
            lambda: self._on_whitelist_selected(include_artists=False)
        )
        menu.addAction(act_track_only)
        menu.exec(self._list.viewport().mapToGlobal(pos))

    def _on_add_blocked_artist(self) -> None:
        artist, ok = QInputDialog.getText(
            self,
            tr("dialog.ru.block_prompt_title"),
            tr("dialog.ru.block_prompt_body"),
        )
        if ok and artist.strip():
            self._rules.add_blocked(artist.strip())
            save_ru_rules(self._rules, self._rules_path)
            self._rescan()
            self._refresh_rules_lists()

    def _on_add_allowed_artist(self) -> None:
        artist, ok = QInputDialog.getText(
            self,
            tr("dialog.ru.allow_prompt_title"),
            tr("dialog.ru.allow_prompt_body"),
        )
        if ok and artist.strip():
            self._rules.add_allowed(artist.strip())
            save_ru_rules(self._rules, self._rules_path)
            self._rescan()
            self._refresh_rules_lists()

    def _on_remove_allowed_artists(self) -> None:
        items = self._allowed_artists_list.selectedItems()
        if not items:
            return
        for item in items:
            self._rules.remove_allowed(str(item.data(Qt.ItemDataRole.UserRole)))
        save_ru_rules(self._rules, self._rules_path)
        self._rescan()
        self._refresh_rules_lists()

    def _on_remove_blocked_artists(self) -> None:
        items = self._blocked_artists_list.selectedItems()
        if not items:
            return
        for item in items:
            self._rules.remove_blocked(str(item.data(Qt.ItemDataRole.UserRole)))
        save_ru_rules(self._rules, self._rules_path)
        self._rescan()
        self._refresh_rules_lists()

    def _on_remove_allowed_tracks(self) -> None:
        items = self._allowed_tracks_list.selectedItems()
        if not items:
            return
        for item in items:
            self._rules.remove_allowed_video(str(item.data(Qt.ItemDataRole.UserRole)))
        save_ru_rules(self._rules, self._rules_path)
        self._rescan()
        self._refresh_rules_lists()

    def _on_confirm(self) -> None:
        self.selected_row_ids = self._checked_row_ids()
        if self.selected_row_ids:
            self.accept()
