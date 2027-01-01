"""Dialogs for moving/copying tracks between playlists and creating new playlists."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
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


class NewPlaylistDialog(QDialog):
    """Creates a new YouTube Music playlist."""

    def __init__(self, tokens: DesignTokens, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Новий плейлист")
        self.setMinimumWidth(tokens.px(440))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel("Створити плейлист")
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        layout.addWidget(QLabel("Назва"))
        self._title_edit = QLineEdit()
        self._title_edit.setPlaceholderText("Наприклад: Улюблене 2027")
        layout.addWidget(self._title_edit)

        layout.addWidget(QLabel("Опис (необов'язково)"))
        self._desc_edit = QPlainTextEdit()
        self._desc_edit.setMaximumHeight(tokens.px(84))
        layout.addWidget(self._desc_edit)

        layout.addWidget(QLabel("Приватність"))
        self._privacy_combo = QComboBox()
        self._privacy_combo.addItem("Приватний (Private)", "PRIVATE")
        self._privacy_combo.addItem("За посиланням (Unlisted)", "UNLISTED")
        self._privacy_combo.addItem("Публічний (Public)", "PUBLIC")
        layout.addWidget(self._privacy_combo)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel_btn = QPushButton("Скасувати")
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        create_btn = QPushButton("Створити")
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
            QMessageBox.warning(self, "Назва обов'язкова", "Введіть назву для нового плейлиста.")
            return
        self.accept()


class TransferTracksDialog(QDialog):
    """Selects a destination playlist for moving or copying selected tracks."""

    def __init__(
        self,
        tokens: DesignTokens,
        playlists: list[Playlist],
        source_playlist_id: str,
        track_count: int,
        mode: str = "move",  # "move" | "copy"
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._mode = mode
        self._playlists = [
            pl
            for pl in playlists
            if pl.is_editable and (mode == "copy" or pl.playlist_id != source_playlist_id)
        ]
        self.selected_playlist_id: str | None = None

        action_title = "Перемістити треки" if mode == "move" else "Копіювати треки"
        self.setWindowTitle(action_title)
        self.setMinimumSize(tokens.px(460), tokens.px(460))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel(action_title)
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        verb = "переміщення" if mode == "move" else "копіювання"
        subtitle = QLabel(f"Оберіть цільовий плейлист для {verb} ({track_count} тр.).")
        subtitle.setObjectName("mutedText")
        layout.addWidget(subtitle)

        self._search = QLineEdit()
        self._search.setObjectName("searchField")
        self._search.setPlaceholderText("Пошук плейлиста…")
        self._search.textChanged.connect(self._populate)
        layout.addWidget(self._search)

        self._list = QListWidget()
        self._list.setObjectName("playlistList")
        self._list.itemDoubleClicked.connect(lambda _: self._on_confirm())
        layout.addWidget(self._list, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel_btn = QPushButton("Скасувати")
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        confirm_label = "Перемістити" if mode == "move" else "Копіювати"
        self._confirm_btn = QPushButton(confirm_label)
        self._confirm_btn.setObjectName("primaryButton")
        self._confirm_btn.clicked.connect(self._on_confirm)
        footer.addWidget(self._confirm_btn)
        layout.addLayout(footer)

        self._populate("")

    def _populate(self, query: str) -> None:
        q = query.strip().lower()
        self._list.clear()
        for pl in self._playlists:
            if q and q not in pl.title.lower():
                continue
            item = QListWidgetItem(f"{pl.title}  ·  {pl.track_count} тр.")
            item.setData(Qt.ItemDataRole.UserRole, pl.playlist_id)
            self._list.addItem(item)
        if self._list.count() > 0:
            self._list.setCurrentRow(0)
        self._confirm_btn.setEnabled(self._list.count() > 0)

    def _on_confirm(self) -> None:
        current = self._list.currentItem()
        if current is None:
            return
        self.selected_playlist_id = str(current.data(Qt.ItemDataRole.UserRole))
        self.accept()
