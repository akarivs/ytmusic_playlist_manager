"""YouTube Music authentication wizard (Browser Headers/Fetch/cURL, JSON file, or Demo)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.domain.exceptions import AuthError
from ytm_manager.i18n import tr
from ytm_manager.infrastructure.youtube.auth import (
    create_browser_auth_file,
    validate_auth_file,
)
from ytm_manager.ui.design.tokens import DesignTokens


class AuthDialog(QDialog):
    """Guides the user through connecting a YouTube Music account securely."""

    def __init__(
        self,
        tokens: DesignTokens,
        default_auth_path: Path,
        current_auth_path: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._default_auth_path = default_auth_path

        self.selected_auth_path: Path | None = None
        self.use_demo_mode: bool = False

        self.setWindowTitle(tr("dialog.auth.window_title"))
        self.setMinimumSize(tokens.px(740), tokens.px(560))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_4)

        title = QLabel(tr("dialog.auth.heading"))
        title.setObjectName("headlineTitle")
        layout.addWidget(title)

        subtitle = QLabel(tr("dialog.auth.subtitle"))
        subtitle.setObjectName("mutedText")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_headers_tab(), tr("dialog.auth.tab_headers"))
        self._tabs.addTab(
            self._build_file_tab(current_auth_path),
            tr("dialog.auth.tab_file"),
        )
        layout.addWidget(self._tabs, 1)

        footer = QHBoxLayout()
        footer.setSpacing(tokens.space_2)

        demo_btn = QPushButton(tr("common.try_demo"))
        demo_btn.setObjectName("tonalButton")
        demo_btn.clicked.connect(self._on_demo)
        footer.addWidget(demo_btn)

        footer.addStretch(1)

        cancel_btn = QPushButton(tr("common.cancel"))
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        self._connect_btn = QPushButton(tr("common.connect"))
        self._connect_btn.setObjectName("primaryButton")
        self._connect_btn.clicked.connect(self._on_connect)
        footer.addWidget(self._connect_btn)

        layout.addLayout(footer)

    def _build_headers_tab(self) -> QWidget:
        t = self._tokens
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(0, t.space_3, 0, 0)
        vbox.setSpacing(t.space_3)

        guide_card = QFrame()
        guide_card.setObjectName("surfaceCard")
        g_layout = QVBoxLayout(guide_card)
        g_layout.setContentsMargins(t.space_4, t.space_3, t.space_4, t.space_3)
        g_layout.setSpacing(t.space_1)

        steps = QLabel(tr("dialog.auth.steps"))
        steps.setObjectName("mutedText")
        steps.setWordWrap(True)
        g_layout.addWidget(steps)
        vbox.addWidget(guide_card)

        self._headers_edit = QPlainTextEdit()
        self._headers_edit.setPlaceholderText(tr("dialog.auth.headers_placeholder"))
        vbox.addWidget(self._headers_edit, 1)
        return tab

    def _build_file_tab(self, current_path: str) -> QWidget:
        t = self._tokens
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(0, t.space_4, 0, 0)
        vbox.setSpacing(t.space_3)

        desc = QLabel(tr("dialog.auth.file_desc"))
        desc.setObjectName("mutedText")
        desc.setWordWrap(True)
        vbox.addWidget(desc)

        row = QHBoxLayout()
        row.setSpacing(t.space_2)
        self._file_input = QLineEdit(current_path)
        self._file_input.setPlaceholderText(str(self._default_auth_path))
        row.addWidget(self._file_input, 1)

        browse_btn = QPushButton(tr("common.browse"))
        browse_btn.clicked.connect(self._on_browse)
        row.addWidget(browse_btn)
        vbox.addLayout(row)
        vbox.addStretch(1)
        return tab

    def _on_browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("dialog.auth.file_picker_title"),
            str(self._default_auth_path.parent),
            "JSON files (*.json);;All files (*)",
        )
        if path:
            self._file_input.setText(path)

    def _on_demo(self) -> None:
        self.use_demo_mode = True
        self.selected_auth_path = None
        self.accept()

    def _on_connect(self) -> None:
        idx = self._tabs.currentIndex()
        try:
            if idx == 0:
                raw_headers = self._headers_edit.toPlainText()
                saved = create_browser_auth_file(raw_headers, self._default_auth_path)
                self.selected_auth_path = saved
            else:
                path_text = self._file_input.text().strip()
                if not path_text:
                    raise AuthError(tr("dialog.auth.file_missing"))
                auth_path = Path(path_text).expanduser()
                validate_auth_file(auth_path)
                self.selected_auth_path = auth_path
            self.use_demo_mode = False
            self.accept()
        except AuthError as exc:
            QMessageBox.warning(self, tr("common.auth_error"), str(exc))
