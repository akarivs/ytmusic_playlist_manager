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

from ytm_manager.i18n import tr
from ytm_manager.ui.design.tokens import DesignTokens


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

        self.setWindowTitle(tr("dialog.artists.window_title"))
        self.setMinimumSize(tokens.px(480), tokens.px(480))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel(
            tr("dialog.artists.heading", playlist=playlist_title, count=len(ranked_artists))
        )
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        subtitle = QLabel(tr("dialog.artists.subtitle"))
        subtitle.setObjectName("mutedText")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        self._search = QLineEdit()
        self._search.setObjectName("searchField")
        self._search.setPlaceholderText(tr("dialog.artists.search_placeholder"))
        self._search.textChanged.connect(self._populate)
        layout.addWidget(self._search)

        self._list = QListWidget()
        self._list.setObjectName("playlistList")
        self._list.itemDoubleClicked.connect(lambda _: self._on_select())
        layout.addWidget(self._list, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        close_btn = QPushButton(tr("common.close"))
        close_btn.clicked.connect(self.reject)
        footer.addWidget(close_btn)

        self._select_btn = QPushButton(tr("dialog.artists.confirm"))
        self._select_btn.setObjectName("primaryButton")
        self._select_btn.clicked.connect(self._on_select)
        footer.addWidget(self._select_btn)
        layout.addLayout(footer)

        self._populate("")

    def _populate(self, query: str) -> None:
        q = query.strip().lower()
        self._list.clear()
        for name, count in self._ranked:
            if q and q not in name.lower():
                continue
            item = QListWidgetItem(tr("dialog.artists.list_item", artist=name, count=count))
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
