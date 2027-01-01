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
from ytm_manager.i18n import tr
from ytm_manager.ui.design.tokens import DesignTokens


class NewPlaylistDialog(QDialog):
    """Creates a new YouTube Music playlist."""

    def __init__(self, tokens: DesignTokens, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("dialog.playlist.new_title"))
        self.setMinimumWidth(tokens.px(440))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel(tr("dialog.playlist.new_heading"))
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        layout.addWidget(QLabel(tr("dialog.playlist.field_title")))
        self._title_edit = QLineEdit()
        self._title_edit.setPlaceholderText(tr("dialog.playlist.title_placeholder"))
        layout.addWidget(self._title_edit)

        layout.addWidget(QLabel(tr("dialog.playlist.field_desc_opt")))
        self._desc_edit = QPlainTextEdit()
        self._desc_edit.setMaximumHeight(tokens.px(84))
        layout.addWidget(self._desc_edit)

        layout.addWidget(QLabel(tr("dialog.playlist.field_privacy")))
        self._privacy_combo = QComboBox()
        self._privacy_combo.addItem(tr("dialog.playlist.privacy_private"), "PRIVATE")
        self._privacy_combo.addItem(tr("dialog.playlist.privacy_unlisted"), "UNLISTED")
        self._privacy_combo.addItem(tr("dialog.playlist.privacy_public"), "PUBLIC")
        layout.addWidget(self._privacy_combo)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel_btn = QPushButton(tr("common.cancel"))
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        create_btn = QPushButton(tr("common.create"))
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
            QMessageBox.warning(
                self,
                tr("dialog.playlist.title_required"),
                tr("dialog.playlist.title_empty"),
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
        self.setWindowTitle(tr("dialog.playlist.edit_title"))
        self.setMinimumWidth(tokens.px(440))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel(tr("dialog.playlist.edit_heading"))
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        layout.addWidget(QLabel(tr("dialog.playlist.field_title")))
        self._title_edit = QLineEdit(playlist.title)
        layout.addWidget(self._title_edit)

        layout.addWidget(QLabel(tr("dialog.playlist.field_desc")))
        self._desc_edit = QPlainTextEdit(playlist.description)
        self._desc_edit.setMaximumHeight(tokens.px(88))
        layout.addWidget(self._desc_edit)

        layout.addWidget(QLabel(tr("dialog.playlist.field_privacy")))
        self._privacy_combo = QComboBox()
        self._privacy_combo.addItem(tr("dialog.playlist.privacy_private"), "PRIVATE")
        self._privacy_combo.addItem(tr("dialog.playlist.privacy_unlisted"), "UNLISTED")
        self._privacy_combo.addItem(tr("dialog.playlist.privacy_public"), "PUBLIC")
        for idx in range(self._privacy_combo.count()):
            if self._privacy_combo.itemData(idx) == playlist.privacy.upper():
                self._privacy_combo.setCurrentIndex(idx)
                break
        layout.addWidget(self._privacy_combo)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel_btn = QPushButton(tr("common.cancel"))
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        save_btn = QPushButton(tr("common.save"))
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
            QMessageBox.warning(
                self,
                tr("dialog.playlist.title_required"),
                tr("dialog.playlist.title_empty"),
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

        is_move = mode == "move"
        action_title = tr("dialog.transfer.move_title" if is_move else "dialog.transfer.copy_title")
        subtitle_key = (
            "dialog.transfer.move_subtitle" if is_move else "dialog.transfer.copy_subtitle"
        )
        confirm_key = "dialog.transfer.move_confirm" if is_move else "dialog.transfer.copy_confirm"

        self.setWindowTitle(action_title)
        self.setMinimumSize(tokens.px(480), tokens.px(500))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel(action_title)
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        subtitle = QLabel(tr(subtitle_key, count=track_count))
        subtitle.setObjectName("mutedText")
        layout.addWidget(subtitle)

        self._search = QLineEdit()
        self._search.setObjectName("searchField")
        self._search.setPlaceholderText(tr("dialog.transfer.search_placeholder"))
        self._search.textChanged.connect(self._populate)
        layout.addWidget(self._search)

        self._list = QListWidget()
        self._list.setObjectName("playlistList")
        self._list.currentItemChanged.connect(lambda _c, _p: self._update_dup_preview())
        self._list.itemDoubleClicked.connect(lambda _: self._on_confirm())
        layout.addWidget(self._list, 1)

        self._skip_dupes_cb = QCheckBox(tr("dialog.transfer.skip_dupes"))
        self._skip_dupes_cb.setChecked(True)
        self._skip_dupes_cb.toggled.connect(lambda _: self._update_dup_preview())
        layout.addWidget(self._skip_dupes_cb)

        self._dup_info_lbl = QLabel("")
        self._dup_info_lbl.setObjectName("captionText")
        self._dup_info_lbl.setWordWrap(True)
        layout.addWidget(self._dup_info_lbl)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel_btn = QPushButton(tr("common.cancel"))
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        self._confirm_btn = QPushButton(tr(confirm_key))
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
        self._list.clear()
        for pl in self._playlists:
            if q and q not in pl.title.lower():
                continue
            item = QListWidgetItem(
                tr("dialog.transfer.list_item", title=pl.title, count=pl.track_count)
            )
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
        if existing == 0:
            self._dup_info_lbl.setText(tr("dialog.transfer.all_new", count=self._track_count))
            return
        to_add = max(0, self._track_count - existing)
        if self._skip_dupes_cb.isChecked():
            key = (
                "dialog.transfer.move_skip_info"
                if self._mode == "move"
                else "dialog.transfer.copy_skip_info"
            )
            self._dup_info_lbl.setText(
                tr(key, existing=existing, total=self._track_count, to_add=to_add)
            )
        else:
            self._dup_info_lbl.setText(
                tr("dialog.transfer.dupes_allowed_info", existing=existing, total=self._track_count)
            )

    def _on_confirm(self) -> None:
        current = self._list.currentItem()
        if current is None:
            return
        self.selected_playlist_id = str(current.data(Qt.ItemDataRole.UserRole))
        self.accept()
