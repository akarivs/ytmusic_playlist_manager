"""Dialog to inspect and stage removal of duplicate tracks in a playlist."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.domain.models import PlaylistTrack
from ytm_manager.i18n import tr
from ytm_manager.ui.design.tokens import DesignTokens
from ytm_manager.ui.widgets.checkable_list import CheckableListWidget


class DuplicatesDialog(QDialog):
    """Lists duplicate track occurrences so the user can review and stage removals safely."""

    def __init__(
        self,
        tokens: DesignTokens,
        playlist_title: str,
        duplicates: list[PlaylistTrack],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.selected_row_ids: list[str] = []

        self.setWindowTitle(tr("dialog.duplicates.window_title"))
        self.setMinimumSize(tokens.px(540), tokens.px(440))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel(tr("dialog.duplicates.heading", count=len(duplicates)))
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        subtitle = QLabel(tr("dialog.duplicates.subtitle", playlist=playlist_title))
        subtitle.setObjectName("mutedText")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        self._list = CheckableListWidget(tokens, toggle_on_row_click=True)
        for track in duplicates:
            text = f"#{track.position + 1}  {track.title} — {track.artists}"
            if track.duration:
                text += f" ({track.duration})"
            item = QListWidgetItem(text)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            item.setData(Qt.ItemDataRole.UserRole, track.row_id)
            self._list.addItem(item)
        layout.addWidget(self._list, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel_btn = QPushButton(tr("common.cancel"))
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        confirm_btn = QPushButton(tr("dialog.duplicates.confirm"))
        confirm_btn.setObjectName("dangerTonalButton")
        confirm_btn.clicked.connect(self._on_confirm)
        footer.addWidget(confirm_btn)
        layout.addLayout(footer)

    def _on_confirm(self) -> None:
        ids: list[str] = []
        for idx in range(self._list.count()):
            item = self._list.item(idx)
            if item.checkState() == Qt.CheckState.Checked:
                ids.append(str(item.data(Qt.ItemDataRole.UserRole)))
        self.selected_row_ids = ids
        self.accept()
