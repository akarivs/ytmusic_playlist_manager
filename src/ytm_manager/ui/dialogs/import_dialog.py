"""Backup import / restore dialog supporting JSON and CSV snapshots."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.domain.exceptions import YtmManagerError
from ytm_manager.domain.models import Playlist
from ytm_manager.i18n import tr
from ytm_manager.services.export_service import ImportedPlaylist, parse_backup_file
from ytm_manager.ui.design.tokens import DesignTokens
from ytm_manager.ui.widgets.checkable_list import CheckableListWidget

IMPORT_OBJ_ROLE = Qt.ItemDataRole.UserRole + 1


class ImportBackupDialog(QDialog):
    """Loads a JSON/CSV backup and stages track additions into existing or new playlists."""

    def __init__(
        self,
        tokens: DesignTokens,
        playlists: list[Playlist],
        active_playlist_id: str | None = None,
        can_create_playlists: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._editable_playlists = [pl for pl in playlists if pl.is_editable]
        self._can_create_playlists = can_create_playlists
        self._loaded: list[ImportedPlaylist] = []

        self.selected_playlists: list[ImportedPlaylist] = []
        self.create_new_playlists: bool = False
        self.target_playlist_id: str | None = None
        self.skip_duplicates: bool = True

        self.setWindowTitle(tr("dialog.import.window_title"))
        self.setMinimumSize(tokens.px(640), tokens.px(520))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_3)

        heading = QLabel(tr("dialog.import.heading"))
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        subtitle = QLabel(tr("dialog.import.subtitle"))
        subtitle.setObjectName("mutedText")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        # File chooser row
        file_row = QHBoxLayout()
        file_row.setSpacing(tokens.space_2)
        self._file_lbl = QLabel(tr("dialog.import.no_file"))
        self._file_lbl.setObjectName("mutedText")
        file_row.addWidget(self._file_lbl, 1)

        browse_btn = QPushButton(tr("dialog.import.browse_btn"))
        browse_btn.setObjectName("tonalButton")
        browse_btn.clicked.connect(self._on_browse)
        file_row.addWidget(browse_btn)
        layout.addLayout(file_row)

        self._list = CheckableListWidget(tokens, toggle_on_row_click=True)
        self._list.itemChanged.connect(self._update_buttons)
        layout.addWidget(self._list, 1)

        # Target destination mode
        self._mode_existing_rb = QRadioButton(tr("dialog.import.mode_existing"))
        self._mode_new_rb = QRadioButton(tr("dialog.import.mode_new"))
        self._mode_new_rb.setEnabled(can_create_playlists)

        if self._editable_playlists:
            self._mode_existing_rb.setChecked(True)
        else:
            self._mode_existing_rb.setEnabled(False)
            self._mode_new_rb.setChecked(can_create_playlists)

        self._mode_existing_rb.toggled.connect(self._update_mode_controls)
        layout.addWidget(self._mode_existing_rb)

        existing_row = QHBoxLayout()
        existing_row.setContentsMargins(tokens.space_5, 0, 0, 0)
        existing_row.setSpacing(tokens.space_2)

        self._target_combo = QComboBox()
        selected_idx = 0
        for idx, pl in enumerate(self._editable_playlists):
            self._target_combo.addItem(
                tr("dialog.transfer.list_item", title=pl.title, count=pl.track_count),
                pl.playlist_id,
            )
            if pl.playlist_id == active_playlist_id:
                selected_idx = idx
        if self._editable_playlists:
            self._target_combo.setCurrentIndex(selected_idx)
        existing_row.addWidget(self._target_combo, 1)

        self._skip_dupes_cb = QCheckBox(tr("dialog.transfer.skip_dupes"))
        self._skip_dupes_cb.setChecked(True)
        existing_row.addWidget(self._skip_dupes_cb)
        layout.addLayout(existing_row)

        layout.addWidget(self._mode_new_rb)

        # Footer
        footer = QHBoxLayout()
        footer.setSpacing(tokens.space_2)
        footer.addStretch(1)

        cancel_btn = QPushButton(tr("common.cancel"))
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        self._confirm_btn = QPushButton(tr("dialog.import.confirm_btn", count=0))
        self._confirm_btn.setObjectName("primaryButton")
        self._confirm_btn.setEnabled(False)
        self._confirm_btn.clicked.connect(self._on_confirm)
        footer.addWidget(self._confirm_btn)
        layout.addLayout(footer)

        self._update_mode_controls()

    def load_file(self, path: Path) -> bool:
        """Load and validate a backup file into the checklist (returns True on success)."""
        try:
            parsed = parse_backup_file(path)
        except YtmManagerError as exc:
            QMessageBox.warning(self, tr("common.operation_error"), str(exc))
            return False

        self._loaded = parsed
        self._file_lbl.setText(path.name)
        self._list.blockSignals(True)
        self._list.clear()
        for pl in parsed:
            text = tr("dialog.import.playlist_item", title=pl.title, count=len(pl.tracks))
            item = QListWidgetItem(text)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            item.setData(IMPORT_OBJ_ROLE, pl)
            self._list.addItem(item)
        self._list.blockSignals(False)
        self._update_buttons()
        return True

    def _on_browse(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            tr("dialog.import.file_dialog_title"),
            "",
            "Backups (*.json *.csv);;JSON (*.json);;CSV (*.csv)",
        )
        if path_str:
            self.load_file(Path(path_str))

    def _checked_playlists(self) -> list[ImportedPlaylist]:
        result: list[ImportedPlaylist] = []
        for idx in range(self._list.count()):
            item = self._list.item(idx)
            if item.checkState() == Qt.CheckState.Checked:
                obj = item.data(IMPORT_OBJ_ROLE)
                if isinstance(obj, ImportedPlaylist):
                    result.append(obj)
        return result

    def _update_mode_controls(self) -> None:
        use_existing = self._mode_existing_rb.isChecked()
        self._target_combo.setEnabled(use_existing and len(self._editable_playlists) > 0)
        self._skip_dupes_cb.setEnabled(use_existing)
        self._update_buttons()

    def _update_buttons(self) -> None:
        checked = self._checked_playlists()
        total_tracks = sum(len(pl.tracks) for pl in checked)
        self._confirm_btn.setText(tr("dialog.import.confirm_btn", count=total_tracks))
        can_target = (
            self._mode_new_rb.isChecked() and self._can_create_playlists
        ) or (
            self._mode_existing_rb.isChecked() and len(self._editable_playlists) > 0
        )
        self._confirm_btn.setEnabled(total_tracks > 0 and can_target)

    def _on_confirm(self) -> None:
        checked = self._checked_playlists()
        if not checked:
            return
        self.selected_playlists = checked
        self.create_new_playlists = self._mode_new_rb.isChecked()
        self.target_playlist_id = (
            str(self._target_combo.currentData()) if not self.create_new_playlists else None
        )
        self.skip_duplicates = self._skip_dupes_cb.isChecked()
        self.accept()
