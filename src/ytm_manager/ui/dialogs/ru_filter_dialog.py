"""Review dialog for identifying and staging removal of Russian-language/origin tracks."""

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
from ytm_manager.ui.design.tokens import DesignTokens
from ytm_manager.ui.i18n import get_language

MATCH_OBJ_ROLE = Qt.ItemDataRole.UserRole + 1


class RuFilterDialog(QDialog):
    """Presents flagged tracks with transparent match reasons and editable allow/block rules."""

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

        is_en = get_language().value == "en"
        self.setWindowTitle("RU Music Filter" if is_en else "Фільтр RU-музики")
        self.setMinimumSize(tokens.px(700), tokens.px(540))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        self._heading = QLabel()
        self._heading.setObjectName("sectionTitle")
        layout.addWidget(self._heading)

        self._subtitle = QLabel()
        self._subtitle.setObjectName("mutedText")
        self._subtitle.setWordWrap(True)
        layout.addWidget(self._subtitle)

        # Selection & rule tools row
        tools_row = QHBoxLayout()
        tools_row.setSpacing(tokens.space_2)

        btn_high = QPushButton("High confidence only" if is_en else "Лише висока впевненість")
        btn_high.setObjectName("smallActionButton")
        btn_high.clicked.connect(self._check_high_only)
        tools_row.addWidget(btn_high)

        btn_all = QPushButton("Check all" if is_en else "Позначити всі")
        btn_all.setObjectName("smallActionButton")
        btn_all.clicked.connect(lambda: self._set_all_checked(True))
        tools_row.addWidget(btn_all)

        btn_none = QPushButton("Uncheck all" if is_en else "Зняти всі")
        btn_none.setObjectName("smallActionButton")
        btn_none.clicked.connect(lambda: self._set_all_checked(False))
        tools_row.addWidget(btn_none)

        tools_row.addStretch(1)

        btn_add_block = QPushButton(
            "+ Block artist" if is_en else "+ Додати виконавця в блок"
        )
        btn_add_block.setObjectName("textButton")
        btn_add_block.clicked.connect(self._on_add_blocked_artist)
        tools_row.addWidget(btn_add_block)
        layout.addLayout(tools_row)

        # Match list (ExtendedSelection so users can highlight 1 or many rows to mark "Not RU")
        self._list = QListWidget()
        self._list.setObjectName("playlistList")
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._list.customContextMenuRequested.connect(self._on_context_menu)
        self._list.itemChanged.connect(self._update_buttons)
        self._list.itemSelectionChanged.connect(self._update_buttons)
        layout.addWidget(self._list, 1)

        # Footer
        footer = QHBoxLayout()
        footer.setSpacing(tokens.space_2)

        self._whitelist_btn = QPushButton()
        self._whitelist_btn.setObjectName("smallActionButton")
        self._whitelist_btn.setToolTip(
            "Whitelist highlighted track(s) and their artists so they never appear again"
            if is_en
            else "Додати виділені треки та їх виконавців у білий список, щоб більше не з'являлись"
        )
        self._whitelist_btn.clicked.connect(self._on_whitelist_selected)
        footer.addWidget(self._whitelist_btn)

        footer.addStretch(1)

        cancel_btn = QPushButton("Close" if is_en else "Закрити")
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        self._confirm_btn = QPushButton()
        self._confirm_btn.setObjectName(
            "dangerTonalButton" if self._can_stage_remove else "primaryButton"
        )
        self._confirm_btn.clicked.connect(self._on_confirm)
        footer.addWidget(self._confirm_btn)
        layout.addLayout(footer)

        self._rescan()

    def _rescan(self, keep_row: int = 0) -> None:
        self._matches = scan_tracks_for_ru(self._tracks, self._rules)
        high_cnt = sum(1 for m in self._matches if m.confidence == RuMatchConfidence.HIGH)
        med_cnt = len(self._matches) - high_cnt
        is_en = get_language().value == "en"

        if is_en:
            self._heading.setText(
                f"RU Filter in «{self._playlist_title}»: {len(self._matches)} found"
            )
        else:
            self._heading.setText(
                f"Фільтр RU у «{self._playlist_title}»: знайдено {len(self._matches)}"
            )

        if not self._matches:
            self._subtitle.setText(
                "No suspicious tracks found. You can still manually block an artist above."
                if is_en
                else "Підозрілих треків не знайдено. Ви можете вручну додати конкретного "
                "виконавця у власний чорний список кнопкою вище."
            )
        else:
            if is_en:
                mode_note = (
                    "Highlight any false positive row(s) and click 'Not RU' to whitelist forever."
                )
                self._subtitle.setText(
                    f"High confidence: {high_cnt} · Review: {med_cnt}. {mode_note}"
                )
            else:
                if self._is_liked:
                    mode_note = (
                        "Виділіть рядок і натисніть «Не RU», щоб прибрати хибне спрацювання "
                        "назавжди. Позначені галочкою підуть у чергу зняття лайків."
                    )
                elif self._is_editable:
                    mode_note = (
                        "Виділіть рядок і натисніть «Не RU», щоб прибрати хибне спрацювання "
                        "назавжди. Позначені галочкою підуть у локальну чергу видалення."
                    )
                else:
                    mode_note = (
                        "Цей плейлист лише для читання — обрані треки буде виділено в таблиці."
                    )
                self._subtitle.setText(
                    f"Висока впевненість: {high_cnt} · Перевірити: {med_cnt}. {mode_note}"
                )

        self._list.blockSignals(True)
        self._list.clear()
        for match in self._matches:
            t = match.track
            if is_en:
                tag = "HIGH" if match.confidence == RuMatchConfidence.HIGH else "REVIEW"
            else:
                tag = "ВИСОКА" if match.confidence == RuMatchConfidence.HIGH else "ПЕРЕВІРИТИ"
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
        is_en = get_language().value == "en"
        checked_cnt = len(self._checked_row_ids())
        if self._is_liked:
            label = (
                f"Stage unlike ({checked_cnt})"
                if is_en
                else f"У чергу зняття лайків ({checked_cnt})"
            )
        elif self._is_editable:
            label = (
                f"Stage removal ({checked_cnt})"
                if is_en
                else f"У чергу видалення ({checked_cnt})"
            )
        else:
            label = (
                f"Select in table ({checked_cnt})"
                if is_en
                else f"Виділити в таблиці ({checked_cnt})"
            )
        self._confirm_btn.setText(label)
        self._confirm_btn.setEnabled(checked_cnt > 0)

        highlighted = self._highlighted_items()
        if highlighted:
            wl_label = (
                f"Not RU — whitelist ({len(highlighted)})"
                if is_en
                else f"Не RU — у білий список ({len(highlighted)})"
            )
        else:
            wl_label = "Not RU — whitelist" if is_en else "Не RU (у білий список)"
        self._whitelist_btn.setText(wl_label)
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

    def _on_context_menu(self, pos: QPoint) -> None:
        item = self._list.itemAt(pos)
        if item is None:
            return
        if not item.isSelected():
            self._list.clearSelection()
            item.setSelected(True)
            self._list.setCurrentItem(item)

        is_en = get_language().value == "en"
        menu = QMenu(self)
        act_both = QAction(
            "Not RU — whitelist track & artist(s)"
            if is_en
            else "Не RU — додати трек і виконавця у білий список",
            self,
        )
        act_both.triggered.connect(lambda: self._on_whitelist_selected(include_artists=True))
        menu.addAction(act_both)

        act_track_only = QAction(
            "Not RU — hide only this track"
            if is_en
            else "Не RU — приховати лише цей трек",
            self,
        )
        act_track_only.triggered.connect(
            lambda: self._on_whitelist_selected(include_artists=False)
        )
        menu.addAction(act_track_only)
        menu.exec(self._list.viewport().mapToGlobal(pos))

    def _on_add_blocked_artist(self) -> None:
        is_en = get_language().value == "en"
        artist, ok = QInputDialog.getText(
            self,
            "Block artist" if is_en else "Додати виконавця у чорний список",
            (
                "Enter exact artist name:"
                if is_en
                else "Введіть точне ім'я виконавця (латиницею або кирилицею):"
            ),
        )
        if ok and artist.strip():
            self._rules.add_blocked(artist.strip())
            save_ru_rules(self._rules, self._rules_path)
            self._rescan()

    def _on_confirm(self) -> None:
        self.selected_row_ids = self._checked_row_ids()
        if self.selected_row_ids:
            self.accept()
