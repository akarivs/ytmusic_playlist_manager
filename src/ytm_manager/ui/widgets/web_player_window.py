"""Single reusable companion window hosting the official music.youtube.com web player."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices
from PySide6.QtNetwork import QNetworkCookie
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.domain.models import PlaylistTrack
from ytm_manager.i18n import tr
from ytm_manager.ui.design.icons import icon
from ytm_manager.ui.design.tokens import DesignTokens

logger = logging.getLogger(__name__)

_DESKTOP_CHROME_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def parse_cookie_header(cookie_header: str) -> list[tuple[str, str]]:
    """Parse an HTTP Cookie header string into (name, value) pairs."""
    pairs: list[tuple[str, str]] = []
    for part in cookie_header.split(";"):
        chunk = part.strip()
        if not chunk or "=" not in chunk:
            continue
        name, value = chunk.split("=", 1)
        name = name.strip()
        value = value.strip()
        if name:
            pairs.append((name, value))
    return pairs


def load_cookies_from_auth_file(auth_path: Path) -> list[tuple[str, str]]:
    """Read cookie pairs from browser.json if present."""
    if not auth_path.exists():
        return []
    try:
        data = json.loads(auth_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return []
        for key, val in data.items():
            if key.lower() == "cookie" and isinstance(val, str):
                return parse_cookie_header(val)
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Could not read cookies from %s: %s", auth_path, exc)
    return []


class _PlayerWebPage(QWebEnginePage):
    """Auto-accepts YouTube Music's 'Leave site?' beforeunload prompt when switching tracks."""

    def javaScriptConfirm(self, _security_origin: QUrl, _msg: str) -> bool:
        return True


class YouTubeMusicWebWindow(QMainWindow):
    """Single-tab official music.youtube.com window reused for every track playback."""

    def __init__(
        self,
        tokens: DesignTokens,
        profile_dir: Path,
        auth_path: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._current_url = ""
        self._closing_permanently = False

        self.setWindowTitle(tr("player.window_title"))
        self.resize(tokens.px(1040), tokens.px(680))
        self.setMinimumSize(tokens.px(760), tokens.px(520))

        # Persistent isolated Chromium profile for music.youtube.com
        profile_dir.mkdir(parents=True, exist_ok=True)
        self._profile = QWebEngineProfile("ytm_studio_web_player", self)
        self._profile.setPersistentStoragePath(str(profile_dir))
        self._profile.setCachePath(str(profile_dir / "cache"))
        self._profile.setHttpUserAgent(_DESKTOP_CHROME_UA)

        if auth_path is not None:
            self.sync_cookies_from_auth(auth_path)

        self._build_ui()
        self.apply_tokens(tokens)

    def _build_ui(self) -> None:
        root = QWidget()
        vbox = QVBoxLayout(root)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)

        # Compact Material 3 header strip
        self._top_bar = QFrame()
        self._top_bar.setObjectName("workspaceHeader")
        self._bar_layout = QHBoxLayout(self._top_bar)

        self._track_lbl = QLabel(tr("player.default_label"))
        font = self._track_lbl.font()
        font.setWeight(font.Weight.DemiBold)
        self._track_lbl.setFont(font)
        self._bar_layout.addWidget(self._track_lbl, 1)

        self._reload_btn = QPushButton(tr("common.refresh"))
        self._reload_btn.setObjectName("smallActionButton")
        self._reload_btn.clicked.connect(lambda: self._view.reload())
        self._bar_layout.addWidget(self._reload_btn)

        self._ext_btn = QPushButton(tr("player.open_external"))
        self._ext_btn.setObjectName("smallActionButton")
        self._ext_btn.clicked.connect(self._open_current_external)
        self._bar_layout.addWidget(self._ext_btn)

        vbox.addWidget(self._top_bar)

        # Single reusable QWebEngineView
        self._view = QWebEngineView(root)
        self._page = _PlayerWebPage(self._profile, self._view)
        settings = self._page.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        self._view.setPage(self._page)

        vbox.addWidget(self._view, 1)
        self.setCentralWidget(root)

    def apply_tokens(self, tokens: DesignTokens) -> None:
        self._tokens = tokens
        c = tokens.colors
        ic = tokens.icon_sm
        self._bar_layout.setContentsMargins(
            tokens.space_4, tokens.space_2, tokens.space_4, tokens.space_2
        )
        self._bar_layout.setSpacing(tokens.space_2)
        self._reload_btn.setText(tr("common.refresh"))
        self._ext_btn.setText(tr("player.open_external"))
        self._reload_btn.setIcon(icon("refresh", c.on_surface_variant, ic))
        self._reload_btn.setIconSize(QSize(ic, ic))
        self._ext_btn.setIcon(icon("external_link", c.on_surface_variant, ic))
        self._ext_btn.setIconSize(QSize(ic, ic))

    def sync_cookies_from_auth(self, auth_path: Path) -> int:
        """Seed YouTube Music session cookies into the embedded profile."""
        pairs = load_cookies_from_auth_file(auth_path)
        if not pairs:
            return 0
        store = self._profile.cookieStore()
        origin = QUrl("https://music.youtube.com")
        for name, value in pairs:
            cookie = QNetworkCookie(
                QByteArray(name.encode("utf-8")),
                QByteArray(value.encode("utf-8")),
            )
            cookie.setDomain(".youtube.com")
            cookie.setPath("/")
            if name.startswith("__Secure-") or name.startswith("__Host-"):
                cookie.setSecure(True)
            store.setCookie(cookie, origin)
        logger.info("Seeded %d session cookies into embedded YouTube Music player", len(pairs))
        return len(pairs)

    def open_track(self, track: PlaylistTrack, url: str) -> None:
        """Navigate the single embedded tab to the requested track."""
        self._current_url = url
        self._track_lbl.setText(f"{track.title} — {track.artists}")
        self.setWindowTitle(f"{track.title} — YouTube Music")
        self._view.setUrl(QUrl(url))
        if not self.isVisible():
            self.show()
        self.raise_()

    def _open_current_external(self) -> None:
        url = self._view.url().toString() or self._current_url
        if url and url.startswith("http"):
            QDesktopServices.openUrl(QUrl(url))

    def shutdown(self) -> None:
        """Cleanly tear down QWebEnginePage before QWebEngineProfile on app exit."""
        self._closing_permanently = True
        self._view.setUrl(QUrl("about:blank"))
        self._view.setPage(None)
        self._page.deleteLater()
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._closing_permanently:
            super().closeEvent(event)
            return
        # Hide & stop playback instead of destroying the profile so reopening is instant
        self._view.setUrl(QUrl("about:blank"))
        self.hide()
        event.ignore()
