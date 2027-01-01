"""In-app docked official music.youtube.com web player powered by QtWebEngine.

Plays tracks directly through YouTube Music's official web interface inside a single
reusable Chromium view—no audio stream scraping or yt-dlp extraction.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from PySide6.QtCore import QByteArray, QSize, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtNetwork import QNetworkCookie
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ytm_manager.domain.models import PlaylistTrack
from ytm_manager.i18n import tr
from ytm_manager.ui.design.icons import icon
from ytm_manager.ui.design.tokens import DesignTokens
from ytm_manager.ui.widgets.elided_label import ElidedLabel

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


class EmbeddedYouTubeMusicPlayer(QFrame):
    """Collapsible in-app bottom dock hosting the official music.youtube.com player."""

    visibility_changed = Signal(bool)

    COMPACT_HEIGHT = 172
    EXPANDED_HEIGHT = 380

    def __init__(
        self,
        tokens: DesignTokens,
        profile_dir: Path,
        auth_path: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("playerDock")
        self._tokens = tokens
        self._profile_dir = profile_dir
        self._auth_path = auth_path
        self._current_url = ""
        self._expanded = False
        self._is_open = False

        # Pre-initialize QWebEngineView and keep this dock unhidden at height 0 before
        # MainWindow.show() on real displays so Qt creates MainWindow with an OpenGLSurface
        # from frame 0. This eliminates the RasterSurface -> OpenGLSurface native window
        # recreation flash on first playback. Keep lazy under headless offscreen tests.
        self._profile: Any = None
        self._page: Any = None
        self._view: Any = None

        self._build_ui()
        self.apply_tokens(tokens)
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            self._ensure_engine()
            self._set_collapsed_state()
        else:
            self.hide()

    @property
    def is_open(self) -> bool:
        return self._is_open

    def _build_ui(self) -> None:
        self._vbox = QVBoxLayout(self)
        self._vbox.setContentsMargins(0, 0, 0, 0)
        self._vbox.setSpacing(0)

        self._top_bar = QFrame()
        self._top_bar.setObjectName("playerDockHeader")
        self._bar_layout = QHBoxLayout(self._top_bar)

        self._track_lbl = ElidedLabel(tr("player.default_label"))
        font = self._track_lbl.font()
        font.setWeight(font.Weight.DemiBold)
        self._track_lbl.setFont(font)
        self._bar_layout.addWidget(self._track_lbl, 1)

        self._play_pause_btn = QPushButton()
        self._play_pause_btn.setObjectName("smallActionButton")
        self._play_pause_btn.clicked.connect(self.toggle_play_pause)
        self._bar_layout.addWidget(self._play_pause_btn)

        self._expand_btn = QPushButton()
        self._expand_btn.setObjectName("smallActionButton")
        self._expand_btn.clicked.connect(self._toggle_expanded)
        self._bar_layout.addWidget(self._expand_btn)

        self._reload_btn = QPushButton()
        self._reload_btn.setObjectName("iconButton")
        self._reload_btn.clicked.connect(self._reload)
        self._bar_layout.addWidget(self._reload_btn)

        self._ext_btn = QPushButton()
        self._ext_btn.setObjectName("iconButton")
        self._ext_btn.clicked.connect(self._open_current_external)
        self._bar_layout.addWidget(self._ext_btn)

        self._close_btn = QPushButton()
        self._close_btn.setObjectName("iconButton")
        self._close_btn.clicked.connect(self.stop_and_hide)
        self._bar_layout.addWidget(self._close_btn)

        self._vbox.addWidget(self._top_bar)

        self._view_holder = QWidget()
        self._view_layout = QVBoxLayout(self._view_holder)
        self._view_layout.setContentsMargins(0, 0, 0, 0)
        self._view_layout.setSpacing(0)
        self._vbox.addWidget(self._view_holder, 1)

    def _ensure_engine(self) -> None:
        if self._view is not None:
            return
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView

        class _PlayerWebPage(QWebEnginePage):
            def javaScriptConfirm(self, _security_origin: QUrl, _msg: str) -> bool:
                return True

        self._profile_dir.mkdir(parents=True, exist_ok=True)
        self._profile = QWebEngineProfile("ytm_studio_web_player", self)
        self._profile.setPersistentStoragePath(str(self._profile_dir))
        self._profile.setCachePath(str(self._profile_dir / "cache"))
        self._profile.setHttpUserAgent(_DESKTOP_CHROME_UA)

        if self._auth_path is not None:
            self.sync_cookies_from_auth(self._auth_path)

        self._view = QWebEngineView(self._view_holder)
        self._page = _PlayerWebPage(self._profile, self._view)
        settings = self._page.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        self._page.setBackgroundColor(QColor(self._tokens.colors.surface_container_low))
        self._view.setPage(self._page)
        self._view.setUrl(QUrl("about:blank"))
        self._view_layout.addWidget(self._view)

    def apply_tokens(self, tokens: DesignTokens) -> None:
        self._tokens = tokens
        c = tokens.colors
        ic = tokens.icon_sm
        self._bar_layout.setContentsMargins(
            tokens.space_4, tokens.space_1, tokens.space_3, tokens.space_1
        )
        self._bar_layout.setSpacing(tokens.space_2)
        self._play_pause_btn.setText(tr("player.play_pause"))
        self._play_pause_btn.setIcon(icon("play", c.on_surface_variant, ic))
        self._play_pause_btn.setIconSize(QSize(ic, ic))
        self._update_expand_label()
        self._reload_btn.setToolTip(tr("common.refresh"))
        self._reload_btn.setIcon(icon("refresh", c.on_surface_variant, ic))
        self._reload_btn.setIconSize(QSize(ic, ic))
        self._ext_btn.setToolTip(tr("player.open_external"))
        self._ext_btn.setIcon(icon("external_link", c.on_surface_variant, ic))
        self._ext_btn.setIconSize(QSize(ic, ic))
        self._close_btn.setToolTip(tr("player.stop_close_tip"))
        self._close_btn.setIcon(icon("close", c.on_surface_variant, ic))
        self._close_btn.setIconSize(QSize(ic, ic))
        if self._page is not None:
            self._page.setBackgroundColor(QColor(c.surface_container_low))
        self._apply_height()

    def _update_expand_label(self) -> None:
        self._expand_btn.setText(
            tr("player.compact" if self._expanded else "player.expand")
        )

    def _set_collapsed_state(self) -> None:
        """Keep widget unhidden at 0px height so QWebEngineView keeps MainWindow on OpenGL."""
        self._is_open = False
        self._top_bar.hide()
        self.setFixedHeight(0)

    def _apply_height(self) -> None:
        if not self._is_open:
            self.setFixedHeight(0)
            return
        self._top_bar.show()
        h = self.EXPANDED_HEIGHT if self._expanded else self.COMPACT_HEIGHT
        self.setFixedHeight(self._tokens.px(h))

    def _toggle_expanded(self) -> None:
        self._expanded = not self._expanded
        self._update_expand_label()
        self._apply_height()
        self.visibility_changed.emit(self._is_open)

    def sync_cookies_from_auth(self, auth_path: Path) -> int:
        """Seed YouTube Music session cookies into the embedded profile."""
        self._auth_path = auth_path
        if self._profile is None:
            return 0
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

    def open_track(
        self,
        track_or_url: PlaylistTrack | str | None = None,
        url: str = "",
        *,
        title: str = "",
        artists: str = "",
    ) -> None:
        """Load and play a track inside the docked official YouTube Music player."""
        if isinstance(track_or_url, PlaylistTrack):
            target_url = url
            display_title = track_or_url.title
            display_artists = track_or_url.artists
        else:
            target_url = url or (track_or_url or "")
            display_title = title or tr("player.default_label")
            display_artists = artists

        if not target_url:
            return
        self._ensure_engine()
        self._current_url = target_url
        label = f"{display_title} — {display_artists}" if display_artists else display_title
        self._track_lbl.setText(label)
        self._view.setUrl(QUrl(target_url))
        was_open = self._is_open
        self._is_open = True
        if not self.isVisible():
            self.show()
        self._apply_height()
        if not was_open:
            self.visibility_changed.emit(True)

    def toggle_play_pause(self) -> None:
        """Toggle playback on YouTube Music's official play/pause button."""
        if self._page is None:
            return
        self._page.runJavaScript(
            "(() => { const b = document.querySelector('#play-pause-button');"
            " if (b) b.click(); })()"
        )

    def _reload(self) -> None:
        if self._view is not None:
            self._view.reload()

    def _open_current_external(self) -> None:
        url = (self._view.url().toString() if self._view is not None else "") or self._current_url
        if url and url.startswith("http"):
            QDesktopServices.openUrl(QUrl(url))

    def stop_and_hide(self) -> None:
        """Stop playback immediately and collapse the docked player panel without surface swap."""
        if self._view is not None:
            self._view.setUrl(QUrl("about:blank"))
        was_open = self._is_open
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            self._is_open = False
            self.hide()
        else:
            self._set_collapsed_state()
        if was_open:
            self.visibility_changed.emit(False)

    def shutdown(self) -> None:
        """Cleanly tear down QWebEnginePage before QWebEngineProfile on app exit."""
        if self._view is not None:
            self._view.setUrl(QUrl("about:blank"))
            self._view.setPage(None)
        if self._page is not None:
            self._page.deleteLater()
            self._page = None
        self._view = None


# Backward-compatible alias
YouTubeMusicWebWindow = EmbeddedYouTubeMusicPlayer
