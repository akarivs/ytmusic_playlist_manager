"""YouTube Music authentication wizard (Embedded Login, Browser Headers/Fetch, JSON, or Demo)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QCloseEvent
from PySide6.QtNetwork import QNetworkCookie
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
from ytm_manager.infrastructure.youtube.auth import (
    create_browser_auth_file,
    create_browser_auth_from_cookies,
    validate_auth_file,
)
from ytm_manager.ui.design.tokens import DesignTokens

_DESKTOP_CHROME_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class AuthDialog(QDialog):
    """Guides the user through connecting a YouTube Music account securely."""

    def __init__(
        self,
        tokens: DesignTokens,
        default_auth_path: Path,
        current_auth_path: str = "",
        web_profile_dir: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._default_auth_path = default_auth_path
        self._web_profile_dir = web_profile_dir
        self._captured_cookies: dict[str, str] = {}
        self._web_initialized = False
        self._web_profile: Any = None
        self._web_page: Any = None
        self._web_view: Any = None

        self.selected_auth_path: Path | None = None
        self.use_demo_mode: bool = False

        self.setWindowTitle("Підключення YouTube Music")
        self.setMinimumSize(tokens.px(740), tokens.px(600))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.space_6, tokens.space_6, tokens.space_6, tokens.space_6)
        layout.setSpacing(tokens.space_4)

        title = QLabel("Підключіть акаунт YouTube Music")
        title.setObjectName("headlineTitle")
        layout.addWidget(title)

        subtitle = QLabel(
            "Дані авторизації зберігаються локально з правами 0600 і використовуються лише для "
            "прямих запитів до YouTube Music. Ви також можете відкрити Demo-режим без акаунта."
        )
        subtitle.setObjectName("mutedText")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_headers_tab(), "Copy as fetch / cURL (надійно)")
        self._embedded_tab_index = -1
        if web_profile_dir is not None:
            self._embedded_tab_index = self._tabs.addTab(
                self._build_embedded_login_tab(),
                "Увійти прямо тут",
            )
        self._file_tab_index = self._tabs.addTab(
            self._build_file_tab(current_auth_path),
            "Готовий файл browser.json",
        )
        self._tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self._tabs, 1)

        # Action footer
        footer = QHBoxLayout()
        footer.setSpacing(tokens.space_2)

        demo_btn = QPushButton("Спробувати Demo-режим")
        demo_btn.setObjectName("tonalButton")
        demo_btn.clicked.connect(self._on_demo)
        footer.addWidget(demo_btn)

        footer.addStretch(1)

        cancel_btn = QPushButton("Скасувати")
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        self._connect_btn = QPushButton("Підключити")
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

        steps = QLabel(
            "1. Відкрийте music.youtube.com у Chrome або Firefox (увійдіть в акаунт).\n"
            "2. Натисніть F12 → Network → у фільтрі введіть «browse».\n"
            "3. На сторінці YouTube Music клікніть «Бібліотека» (Library) — "
            "у списку з'явиться POST-запит browse.\n"
            "4. У Chrome: правий клік по browse → Copy → Copy as fetch (Node.js) "
            "або Copy as cURL (bash).\n"
            "   У Firefox: правий клік по browse → Copy → Copy Request Headers.\n"
            "5. Вставте скопійоване нижче та натисніть «Підключити»."
        )
        steps.setObjectName("mutedText")
        steps.setWordWrap(True)
        g_layout.addWidget(steps)
        vbox.addWidget(guide_card)

        self._headers_edit = QPlainTextEdit()
        self._headers_edit.setPlaceholderText(
            "Вставте сюди Copy as fetch (Node.js), Copy as cURL (bash) з Chrome\n"
            "або Request Headers із Firefox..."
        )
        vbox.addWidget(self._headers_edit, 1)
        return tab

    def _build_embedded_login_tab(self) -> QWidget:
        t = self._tokens
        tab = QWidget()
        self._embedded_layout = QVBoxLayout(tab)
        self._embedded_layout.setContentsMargins(0, t.space_3, 0, 0)
        self._embedded_layout.setSpacing(t.space_2)

        top_row = QHBoxLayout()
        top_row.setSpacing(t.space_2)

        self._web_status_pill = QLabel("Очікування входу…")
        self._web_status_pill.setObjectName("pillPending")
        top_row.addWidget(self._web_status_pill)

        note = QLabel(
            "Увійдіть у YouTube Music нижче — cookies підхопляться автоматично. "
            "Якщо Google заблокує вбудований браузер, скористайтесь першою вкладкою."
        )
        note.setObjectName("captionText")
        note.setWordWrap(True)
        top_row.addWidget(note, 1)

        self._embedded_layout.addLayout(top_row)

        self._web_host = QFrame()
        self._web_host.setObjectName("surfaceCard")
        self._web_host_layout = QVBoxLayout(self._web_host)
        self._web_host_layout.setContentsMargins(1, 1, 1, 1)
        self._embedded_layout.addWidget(self._web_host, 1)
        return tab

    def _ensure_embedded_browser(self) -> None:
        if self._web_initialized or self._web_profile_dir is None:
            return
        self._web_initialized = True

        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView

        self._web_profile_dir.mkdir(parents=True, exist_ok=True)
        self._web_profile = QWebEngineProfile("ytm_studio_web_player", self)
        self._web_profile.setPersistentStoragePath(str(self._web_profile_dir))
        self._web_profile.setCachePath(str(self._web_profile_dir / "cache"))
        self._web_profile.setHttpUserAgent(_DESKTOP_CHROME_UA)

        store = self._web_profile.cookieStore()
        store.cookieAdded.connect(self._on_cookie_added)
        store.loadAllCookies()

        self._web_view = QWebEngineView(self._web_host)
        self._web_page = QWebEnginePage(self._web_profile, self._web_view)
        self._web_page.settings().setAttribute(
            QWebEngineSettings.WebAttribute.LocalStorageEnabled,
            True,
        )
        self._web_view.setPage(self._web_page)
        self._web_host_layout.addWidget(self._web_view)
        self._web_view.setUrl(QUrl("https://music.youtube.com"))

    def _on_tab_changed(self, index: int) -> None:
        if index == self._embedded_tab_index:
            self._ensure_embedded_browser()

    def _on_cookie_added(self, cookie: QNetworkCookie) -> None:
        domain = cookie.domain().lower()
        if "youtube.com" not in domain:
            return
        name = bytes(cookie.name()).decode("utf-8", errors="ignore").strip()
        value = bytes(cookie.value()).decode("utf-8", errors="ignore").strip()
        if not name or not value:
            return
        self._captured_cookies[name] = value
        self._update_web_auth_status()

    def _has_valid_web_session(self) -> bool:
        has_sapisid = bool(
            self._captured_cookies.get("SAPISID")
            or self._captured_cookies.get("__Secure-3PAPISID")
        )
        has_sid = bool(
            self._captured_cookies.get("SID")
            or self._captured_cookies.get("__Secure-3PSID")
        )
        return has_sapisid and has_sid

    def _update_web_auth_status(self) -> None:
        if self._has_valid_web_session():
            self._web_status_pill.setText("Сесію знайдено — натисніть «Підключити»")
            self._web_status_pill.setObjectName("pillSynced")
            self._web_status_pill.style().unpolish(self._web_status_pill)
            self._web_status_pill.style().polish(self._web_status_pill)

    def _build_file_tab(self, current_path: str) -> QWidget:
        t = self._tokens
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(0, t.space_4, 0, 0)
        vbox.setSpacing(t.space_3)

        desc = QLabel(
            "Якщо ви вже створювали файл browser.json або oauth.json через ytmusicapi, "
            "оберіть його нижче."
        )
        desc.setObjectName("mutedText")
        desc.setWordWrap(True)
        vbox.addWidget(desc)

        row = QHBoxLayout()
        row.setSpacing(t.space_2)
        self._file_input = QLineEdit(current_path)
        self._file_input.setPlaceholderText(str(self._default_auth_path))
        row.addWidget(self._file_input, 1)

        browse_btn = QPushButton("Огляд…")
        browse_btn.clicked.connect(self._on_browse)
        row.addWidget(browse_btn)
        vbox.addLayout(row)
        vbox.addStretch(1)
        return tab

    def _on_browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Оберіть файл авторизації YouTube Music",
            str(self._default_auth_path.parent),
            "JSON files (*.json);;All files (*)",
        )
        if path:
            self._file_input.setText(path)

    def _on_demo(self) -> None:
        self.use_demo_mode = True
        self.selected_auth_path = None
        self._cleanup_web()
        self.accept()

    def _on_connect(self) -> None:
        idx = self._tabs.currentIndex()
        try:
            if idx == 0:
                raw_headers = self._headers_edit.toPlainText()
                saved = create_browser_auth_file(raw_headers, self._default_auth_path)
                self.selected_auth_path = saved
            elif idx == self._embedded_tab_index:
                saved = create_browser_auth_from_cookies(
                    self._captured_cookies,
                    self._default_auth_path,
                )
                self.selected_auth_path = saved
            else:
                path_text = self._file_input.text().strip()
                if not path_text:
                    raise AuthError("Вкажіть шлях до файлу JSON.")
                auth_path = Path(path_text).expanduser()
                validate_auth_file(auth_path)
                self.selected_auth_path = auth_path
            self.use_demo_mode = False
            self._cleanup_web()
            self.accept()
        except AuthError as exc:
            QMessageBox.warning(self, "Помилка авторизації", str(exc))

    def _cleanup_web(self) -> None:
        if self._web_view is not None and self._web_page is not None:
            self._web_view.setUrl(QUrl("about:blank"))
            self._web_view.setPage(None)
            self._web_page.deleteLater()
            self._web_page = None

    def reject(self) -> None:
        self._cleanup_web()
        super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._cleanup_web()
        super().closeEvent(event)
