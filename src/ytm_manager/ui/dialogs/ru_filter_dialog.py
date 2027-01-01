"""Review dialog for identifying and staging removal of Russian-language/origin tracks."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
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

MATCH_OBJ_ROLE = Qt.ItemDataRole.UserRole + 1


class RuFilterDialog(QDialog):
    """Presents flagged tracks with transparent match reasons and editable custom rules."""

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

        self.setWindowTitle("Фільтр RU-музики")
        self.setMinimumSize(tokens.px(660), tokens.px(520))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        self._heading = QLabel("Аналіз плейлиста")
        self._heading.setObjectName("sectionTitle")
        layout.addWidget(self._heading)

        self._subtitle = QLabel()
        self._subtitle.setObjectName("mutedText")
        self._subtitle.setWordWrap(True)
        layout.addWidget(self._subtitle)

        # Selection & rule tools row
        tools_row = QHBoxLayout()
        tools_row.setSpacing(tokens.space_2)

        btn_high = QPushButton("Лише висока впевненість")
        btn_high.setObjectName("smallActionButton")
        btn_high.clicked.connect(self._check_high_only)
        tools_row.addWidget(btn_high)

        btn_all = QPushButton("Позначити всі")
        btn_all.setObjectName("smallActionButton")
        btn_all.clicked.connect(lambda: self._set_all_checked(True))
        tools_row.addWidget(btn_all)

        btn_none = QPushButton("Зняти всі")
        btn_none.setObjectName("smallActionButton")
        btn_none.clicked.connect(lambda: self._set_all_checked(False))
        tools_row.addWidget(btn_none)

        tools_row.addStretch(1)

        btn_add_block = QPushButton("+ Додати виконавця в блок")
        btn_add_block.setObjectName("textButton")
        btn_add_block.clicked.connect(self._on_add_blocked_artist)
        tools_row.addWidget(btn_add_block)
        layout.addLayout(tools_row)

        # Match list
        self._list = QListWidget()
        self._list.setObjectName("playlistList")
        self._list.itemChanged.connect(self._update_confirm_button)
        layout.addWidget(self._list, 1)

        # Footer
        footer = QHBoxLayout()
        footer.setSpacing(tokens.space_2)

        self._whitelist_btn = QPushButton("Не RU (у білий список)")
        self._whitelist_btn.setObjectName("smallActionButton")
        self._whitelist_btn.setToolTip(
            "Додати виконавця виділеного рядка у білий список, щоб більше не позначати його"
        )
        self._whitelist_btn.clicked.connect(self._on_whitelist_current)
        footer.addWidget(self._whitelist_btn)

        footer.addStretch(1)

        cancel_btn = QPushButton("Закрити")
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

    def _rescan(self) -> None:
        self._matches = scan_tracks_for_ru(self._tracks, self._rules)
        high_cnt = sum(1 for m in self._matches if m.confidence == RuMatchConfidence.HIGH)
        med_cnt = len(self._matches) - high_cnt

        self._heading.setText(
            f"Фільтр RU у «{self._playlist_title}»: знайдено {len(self._matches)}"
        )
        if not self._matches:
            self._subtitle.setText(
                "Підозрілих треків не знайдено. Ви можете вручну додати конкретного "
                "виконавця у власний чорний список кнопкою вище."
            )
        else:
            if self._is_liked:
                mode_note = (
                    "Треки високої впевненості позначені автоматично. "
                    "Для «Сподобалося» обрані треки буде додано в чергу зняття лайків."
                )
            elif self._is_editable:
                mode_note = (
                    "Треки високої впевненості позначені автоматично; середня впевненість потребує "
                    "вашої перевірки. Видалення потрапить у локальну чергу перед синхронізацією."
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
            tag = "ВИСОКА" if match.confidence == RuMatchConfidence.HIGH else "ПЕРЕВІРИТИ"
            text = f"#{t.position + 1}  {t.title} — {t.artists}  [{tag}: {match.reason}]"
            item = QListWidgetItem(text)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            checked = match.confidence == RuMatchConfidence.HIGH
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, t.row_id)
            item.setData(MATCH_OBJ_ROLE, match)
            self._list.addItem(item)
        self._list.blockSignals(False)

        self._whitelist_btn.setEnabled(len(self._matches) > 0)
        self._update_confirm_button()

    def _checked_row_ids(self) -> list[str]:
        ids: list[str] = []
        for idx in range(self._list.count()):
            item = self._list.item(idx)
            if item.checkState() == Qt.CheckState.Checked:
                ids.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return ids

    def _update_confirm_button(self) -> None:
        count = len(self._checked_row_ids())
        if self._is_liked:
            self._confirm_btn.setText(f"У чергу зняття лайків ({count})")
        elif self._is_editable:
            self._confirm_btn.setText(f"У чергу видалення ({count})")
        else:
            self._confirm_btn.setText(f"Виділити в таблиці ({count})")
        self._confirm_btn.setEnabled(count > 0)

    def _check_high_only(self) -> None:
        self._list.blockSignals(True)
        for idx in range(self._list.count()):
            item = self._list.item(idx)
            match: RuMatch | None = item.data(MATCH_OBJ_ROLE)
            is_high = match is not None and match.confidence == RuMatchConfidence.HIGH
            item.setCheckState(Qt.CheckState.Checked if is_high else Qt.CheckState.Unchecked)
        self._list.blockSignals(False)
        self._update_confirm_button()

    def _set_all_checked(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self._list.blockSignals(True)
        for idx in range(self._list.count()):
            self._list.item(idx).setCheckState(state)
        self._list.blockSignals(False)
        self._update_confirm_button()

    def _on_whitelist_current(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        match: RuMatch | None = item.data(MATCH_OBJ_ROLE)
        if match is None:
            return
        artist = match.matched_artist or match.track.artists
        if artist:
            self._rules.add_allowed(artist)
            save_ru_rules(self._rules, self._rules_path)
            self._rescan()

    def _on_add_blocked_artist(self) -> None:
        artist, ok = QInputDialog.getText(
            self,
            "Додати виконавця у чорний список",
            "Введіть точне ім'я виконавця (латиницею або кирилицею):",
        )
        if ok and artist.strip():
            self._rules.add_blocked(artist.strip())
            save_ru_rules(self._rules, self._rules_path)
            self._rescan()

    def _on_confirm(self) -> None:
        self.selected_row_ids = self._checked_row_ids()
        if self.selected_row_ids:
            self.accept()
