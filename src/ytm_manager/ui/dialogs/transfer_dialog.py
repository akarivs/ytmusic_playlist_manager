"""Dialogs for transferring tracks (with duplicate skip), creating, and editing playlists."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.domain.models import Playlist
from ytm_manager.ui.design.tokens import DesignTokens
from ytm_manager.ui.i18n import get_language


class NewPlaylistDialog(QDialog):
    """Creates a new YouTube Music playlist."""

    def __init__(self, tokens: DesignTokens, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        is_en = get_language().value == "en"
        self.setWindowTitle("New Playlist" if is_en else "Новий плейлист")
        self.setMinimumWidth(tokens.px(440))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel("Create playlist" if is_en else "Створити плейлист")
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        layout.addWidget(QLabel("Title" if is_en else "Назва"))
        self._title_edit = QLineEdit()
        self._title_edit.setPlaceholderText(
            "e.g. Favorites 2027" if is_en else "Наприклад: Улюблене 2027"
        )
        layout.addWidget(self._title_edit)

        layout.addWidget(QLabel("Description (optional)" if is_en else "Опис (необов'язково)"))
        self._desc_edit = QPlainTextEdit()
        self._desc_edit.setMaximumHeight(tokens.px(84))
        layout.addWidget(self._desc_edit)

        layout.addWidget(QLabel("Privacy" if is_en else "Приватність"))
        self._privacy_combo = QComboBox()
        self._privacy_combo.addItem("Private" if is_en else "Приватний (Private)", "PRIVATE")
        self._privacy_combo.addItem("Unlisted" if is_en else "За посиланням (Unlisted)", "UNLISTED")
        self._privacy_combo.addItem("Public" if is_en else "Публічний (Public)", "PUBLIC")
        layout.addWidget(self._privacy_combo)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel_btn = QPushButton("Cancel" if is_en else "Скасувати")
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        create_btn = QPushButton("Create" if is_en else "Створити")
        create_btn.setObjectName("primaryButton")
        create_btn.clicked.connect(self._on_accept)
        footer.addWidget(create_btn)
        layout.addLayout(footer)

    @property
    def playlist_title(self) -> str:
        return self._title_edit.text().strip()

    @property
    def playlist_description(self) -> str:
        return self._desc_edit.toPlainText().strip()

    @property
    def playlist_privacy(self) -> str:
        return str(self._privacy_combo.currentData())

    def _on_accept(self) -> None:
        if not self.playlist_title:
            is_en = get_language().value == "en"
            QMessageBox.warning(
                self,
                "Title required" if is_en else "Назва обов'язкова",
                "Enter a playlist title." if is_en else "Введіть назву для нового плейлиста.",
            )
            return
        self.accept()


class EditPlaylistDialog(QDialog):
    """Edits title, description, and privacy of an existing user playlist."""

    def __init__(
        self,
        tokens: DesignTokens,
        playlist: Playlist,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        is_en = get_language().value == "en"
        self.setWindowTitle("Edit Playlist" if is_en else "Редагувати плейлист")
        self.setMinimumWidth(tokens.px(440))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel("Edit playlist metadata" if is_en else "Редагувати плейлист")
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        layout.addWidget(QLabel("Title" if is_en else "Назва"))
        self._title_edit = QLineEdit(playlist.title)
        layout.addWidget(self._title_edit)

        layout.addWidget(QLabel("Description" if is_en else "Опис"))
        self._desc_edit = QPlainTextEdit(playlist.description)
        self._desc_edit.setMaximumHeight(tokens.px(88))
        layout.addWidget(self._desc_edit)

        layout.addWidget(QLabel("Privacy" if is_en else "Приватність"))
        self._privacy_combo = QComboBox()
        self._privacy_combo.addItem("Private" if is_en else "Приватний (Private)", "PRIVATE")
        self._privacy_combo.addItem("Unlisted" if is_en else "За посиланням (Unlisted)", "UNLISTED")
        self._privacy_combo.addItem("Public" if is_en else "Публічний (Public)", "PUBLIC")
        for idx in range(self._privacy_combo.count()):
            if self._privacy_combo.itemData(idx) == playlist.privacy.upper():
                self._privacy_combo.setCurrentIndex(idx)
                break
        layout.addWidget(self._privacy_combo)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel_btn = QPushButton("Cancel" if is_en else "Скасувати")
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        save_btn = QPushButton("Save" if is_en else "Зберегти")
        save_btn.setObjectName("primaryButton")
        save_btn.clicked.connect(self._on_accept)
        footer.addWidget(save_btn)
        layout.addLayout(footer)

    @property
    def playlist_title(self) -> str:
        return self._title_edit.text().strip()

    @property
    def playlist_description(self) -> str:
        return self._desc_edit.toPlainText().strip()

    @property
    def playlist_privacy(self) -> str:
        return str(self._privacy_combo.currentData())

    def _on_accept(self) -> None:
        if not self.playlist_title:
            is_en = get_language().value == "en"
            QMessageBox.warning(
                self,
                "Title required" if is_en else "Назва обов'язкова",
                (
                    "Playlist title cannot be empty."
                    if is_en
                    else "Назва плейлиста не може бути порожньою."
                ),
            )
            return
        self.accept()


class TransferTracksDialog(QDialog):
    """Selects a destination playlist for moving or copying tracks with duplicate preview."""

    def __init__(
        self,
        tokens: DesignTokens,
        playlists: list[Playlist],
        source_playlist_id: str,
        track_count: int,
        mode: str = "move",  # "move" | "copy"
        duplicate_counter: Callable[[str], int] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._mode = mode
        self._track_count = track_count
        self._duplicate_counter = duplicate_counter
        self._playlists = [
            pl
            for pl in playlists
            if pl.is_editable and (mode == "copy" or pl.playlist_id != source_playlist_id)
        ]
        self.selected_playlist_id: str | None = None

        is_en = get_language().value == "en"
        if is_en:
            action_title = "Move Tracks" if mode == "move" else "Copy Tracks"
            verb = "moving" if mode == "move" else "copying"
            subtitle_text = f"Select destination playlist for {verb} ({track_count} tracks)."
            confirm_label = "Move" if mode == "move" else "Copy"
        else:
            action_title = "Перемістити треки" if mode == "move" else "Копіювати треки"
            verb = "переміщення" if mode == "move" else "копіювання"
            subtitle_text = f"Оберіть цільовий плейлист для {verb} ({track_count} тр.)."
            confirm_label = "Перемістити" if mode == "move" else "Копіювати"

        self.setWindowTitle(action_title)
        self.setMinimumSize(tokens.px(480), tokens.px(500))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel(action_title)
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        subtitle = QLabel(subtitle_text)
        subtitle.setObjectName("mutedText")
        layout.addWidget(subtitle)

        self._search = QLineEdit()
        self._search.setObjectName("searchField")
        self._search.setPlaceholderText("Search playlists…" if is_en else "Пошук плейлиста…")
        self._search.textChanged.connect(self._populate)
        layout.addWidget(self._search)

        self._list = QListWidget()
        self._list.setObjectName("playlistList")
        self._list.currentItemChanged.connect(lambda _c, _p: self._update_dup_preview())
        self._list.itemDoubleClicked.connect(lambda _: self._on_confirm())
        layout.addWidget(self._list, 1)

        self._skip_dupes_cb = QCheckBox(
            "Skip tracks already in destination playlist"
            if is_en
            else "Пропускати треки, які вже є в цільовому плейлисті"
        )
        self._skip_dupes_cb.setChecked(True)
        self._skip_dupes_cb.toggled.connect(lambda _: self._update_dup_preview())
        layout.addWidget(self._skip_dupes_cb)

        self._dup_info_lbl = QLabel("")
        self._dup_info_lbl.setObjectName("captionText")
        self._dup_info_lbl.setWordWrap(True)
        layout.addWidget(self._dup_info_lbl)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel_btn = QPushButton("Cancel" if is_en else "Скасувати")
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        self._confirm_btn = QPushButton(confirm_label)
        self._confirm_btn.setObjectName("primaryButton")
        self._confirm_btn.clicked.connect(self._on_confirm)
        footer.addWidget(self._confirm_btn)
        layout.addLayout(footer)

        self._populate("")

    @property
    def skip_duplicates(self) -> bool:
        return self._skip_dupes_cb.isChecked()

    def _populate(self, query: str) -> None:
        q = query.strip().lower()
        is_en = get_language().value == "en"
        unit = "tracks" if is_en else "тр."
        self._list.clear()
        for pl in self._playlists:
            if q and q not in pl.title.lower():
                continue
            item = QListWidgetItem(f"{pl.title}  ·  {pl.track_count} {unit}")
            item.setData(Qt.ItemDataRole.UserRole, pl.playlist_id)
            self._list.addItem(item)
        if self._list.count() > 0:
            self._list.setCurrentRow(0)
        self._confirm_btn.setEnabled(self._list.count() > 0)
        self._update_dup_preview()

    def _update_dup_preview(self) -> None:
        current = self._list.currentItem()
        if current is None or self._duplicate_counter is None:
            self._dup_info_lbl.setText("")
            return
        target_pid = str(current.data(Qt.ItemDataRole.UserRole))
        existing = self._duplicate_counter(target_pid)
        is_en = get_language().value == "en"
        if existing == 0:
            self._dup_info_lbl.setText(
                f"All {self._track_count} tracks are new to this playlist."
                if is_en
                else f"Усі {self._track_count} треків нові для цього плейлиста."
            )
            return
        to_add = max(0, self._track_count - existing)
        if self._skip_dupes_cb.isChecked():
            if self._mode == "move":
                self._dup_info_lbl.setText(
                    f"{existing} of {self._track_count} already in destination — will add "
                    f"{to_add} new and remove all {self._track_count} from source."
                    if is_en
                    else f"{existing} із {self._track_count} уже є в цільовому — буде додано "
                    f"{to_add} нових і прибрано всі {self._track_count} із вихідного."
                )
            else:
                self._dup_info_lbl.setText(
                    f"{existing} of {self._track_count} already in destination — will add {to_add}."
                    if is_en
                    else (
                        f"{existing} із {self._track_count} уже є в цільовому — "
                        f"буде додано {to_add}."
                    )
                )
        else:
            self._dup_info_lbl.setText(
                (
                    f"{existing} of {self._track_count} already exist in destination "
                    "(duplicates allowed)."
                )
                if is_en
                else (
                    f"{existing} із {self._track_count} уже є в цільовому "
                    "(буде додано повторно)."
                )
            )

    def _on_confirm(self) -> None:
        current = self._list.currentItem()
        if current is None:
            return
        self.selected_playlist_id = str(current.data(Qt.ItemDataRole.UserRole))
        self.accept()
