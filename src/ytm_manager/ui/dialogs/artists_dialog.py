"""Dialog listing top artists in the active playlist for instant bulk selection."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.ui.design.tokens import DesignTokens
from ytm_manager.ui.i18n import get_language


class ArtistsDialog(QDialog):
    """Ranks artists by track count in a playlist and lets the user select all their tracks."""

    def __init__(
        self,
        tokens: DesignTokens,
        playlist_title: str,
        ranked_artists: list[tuple[str, int]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ranked = ranked_artists
        self.selected_artist: str | None = None

        is_en = get_language().value == "en"
        self.setWindowTitle("Top Artists" if is_en else "Виконавці плейлиста")
        self.setMinimumSize(tokens.px(480), tokens.px(480))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel(
            f"Artists in «{playlist_title}» ({len(ranked_artists)})"
            if is_en
            else f"Виконавці в «{playlist_title}» ({len(ranked_artists)})"
        )
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        subtitle = QLabel(
            "Select an artist to highlight all their tracks in the table for bulk actions."
            if is_en
            else "Оберіть виконавця, щоб виділити всі його треки в таблиці для масових дій."
        )
        subtitle.setObjectName("mutedText")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        self._search = QLineEdit()
        self._search.setObjectName("searchField")
        self._search.setPlaceholderText("Filter artists…" if is_en else "Пошук виконавця…")
        self._search.textChanged.connect(self._populate)
        layout.addWidget(self._search)

        self._list = QListWidget()
        self._list.setObjectName("playlistList")
        self._list.itemDoubleClicked.connect(lambda _: self._on_select())
        layout.addWidget(self._list, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        close_btn = QPushButton("Close" if is_en else "Закрити")
        close_btn.clicked.connect(self.reject)
        footer.addWidget(close_btn)

        self._select_btn = QPushButton(
            "Select tracks in table" if is_en else "Виділити треки в таблиці"
        )
        self._select_btn.setObjectName("primaryButton")
        self._select_btn.clicked.connect(self._on_select)
        footer.addWidget(self._select_btn)
        layout.addLayout(footer)

        self._populate("")

    def _populate(self, query: str) -> None:
        q = query.strip().lower()
        is_en = get_language().value == "en"
        unit = "tracks" if is_en else "тр."
        self._list.clear()
        for name, count in self._ranked:
            if q and q not in name.lower():
                continue
            item = QListWidgetItem(f"{name}  ·  {count} {unit}")
            item.setData(Qt.ItemDataRole.UserRole, name)
            self._list.addItem(item)
        if self._list.count() > 0:
            self._list.setCurrentRow(0)
        self._select_btn.setEnabled(self._list.count() > 0)

    def _on_select(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        self.selected_artist = str(item.data(Qt.ItemDataRole.UserRole))
        self.accept()
