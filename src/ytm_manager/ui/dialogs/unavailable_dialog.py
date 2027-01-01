"""Dialog listing unavailable (removed/region-locked) tracks for safe bulk cleanup."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.domain.models import PlaylistTrack
from ytm_manager.ui.design.tokens import DesignTokens
from ytm_manager.ui.i18n import get_language


class UnavailableTracksDialog(QDialog):
    """Presents tracks flagged unavailable by YouTube Music for one-click staged removal."""

    def __init__(
        self,
        tokens: DesignTokens,
        playlist_title: str,
        tracks: list[PlaylistTrack],
        is_liked: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.selected_row_ids: list[str] = []

        is_en = get_language().value == "en"
        self.setWindowTitle("Unavailable Tracks" if is_en else "Недоступні треки")
        self.setMinimumSize(tokens.px(560), tokens.px(440))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel(
            f"Unavailable tracks in «{playlist_title}»: {len(tracks)}"
            if is_en
            else f"Недоступні треки в «{playlist_title}»: {len(tracks)}"
        )
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        subtitle = QLabel(
            "These tracks are grayed out or removed on YouTube Music. "
            "Checked items will be staged for removal."
            if is_en
            else "Ці треки видалені або недоступні на YouTube Music. "
            "Позначені позиції буде додано в локальну чергу очищення."
        )
        subtitle.setObjectName("mutedText")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        self._list = QListWidget()
        self._list.setObjectName("playlistList")
        for track in tracks:
            text = f"#{track.position + 1}  {track.title} — {track.artists}"
            item = QListWidgetItem(text)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            item.setData(Qt.ItemDataRole.UserRole, track.row_id)
            self._list.addItem(item)
        layout.addWidget(self._list, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel_btn = QPushButton("Cancel" if is_en else "Скасувати")
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        if is_en:
            btn_text = "Stage unlike" if is_liked else "Stage removal"
        else:
            btn_text = "У чергу зняття лайків" if is_liked else "Позначити для видалення"
        confirm_btn = QPushButton(btn_text)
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
