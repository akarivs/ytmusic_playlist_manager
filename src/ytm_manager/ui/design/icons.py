"""Crisp HiDPI Material Symbols-style vector SVG icon renderer."""

from __future__ import annotations

import tempfile
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_SVG_PATHS: dict[str, str] = {
    "sync": (
        '<path d="M21 12a9 9 0 0 1-15.3 6.4L3 16"/>'
        '<path d="M3 12a9 9 0 0 1 15.3-6.4L21 8"/>'
        '<polyline points="21 3 21 8 16 8"/>'
        '<polyline points="3 21 3 16 8 16"/>'
    ),
    "cloud_upload": (
        '<path d="M12 16V9"/>'
        '<polyline points="8.5 12.5 12 9 15.5 12.5"/>'
        '<path d="M20 16.5A4.5 4.5 0 0 0 18 8h-1.26A7 7 0 1 0 4 14.5"/>'
    ),
    "refresh": (
        '<path d="M20 11a8 8 0 1 0 2 5.3"/>'
        '<polyline points="20 4 20 11 13 11"/>'
    ),
    "playlist": (
        '<line x1="3" y1="6" x2="17" y2="6"/>'
        '<line x1="3" y1="11" x2="17" y2="11"/>'
        '<line x1="3" y1="16" x2="11" y2="16"/>'
        '<circle cx="17.5" cy="17.5" r="2.5"/>'
        '<path d="M20 17.5V10l2 .8"/>'
    ),
    "liked": (
        '<path d="M12 20.5l-1.4-1.3C5.4 14.6 2 11.5 2 7.8 2 5 4.2 3 6.9 3c1.6 0 3.1.8 4.1 2 '
        '1-1.2 2.5-2 4.1-2C17.8 3 20 5 20 7.8c0 3.7-3.4 6.8-8.6 11.4L12 20.5z"/>'
    ),
    "trash": (
        '<polyline points="3 6 5 6 21 6"/>'
        '<path d="M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2"/>'
        '<path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>'
        '<line x1="10" y1="11" x2="10" y2="17"/>'
        '<line x1="14" y1="11" x2="14" y2="17"/>'
    ),
    "move": (
        '<path d="M5 12h14"/>'
        '<polyline points="13 6 19 12 13 18"/>'
    ),
    "copy": (
        '<rect x="9" y="9" width="11" height="11" rx="2"/>'
        '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>'
    ),
    "undo": (
        '<polyline points="9 14 4 9 9 4"/>'
        '<path d="M20 20v-7a4 4 0 0 0-4-4H4"/>'
    ),
    "plus": (
        '<line x1="12" y1="5" x2="12" y2="19"/>'
        '<line x1="5" y1="12" x2="19" y2="12"/>'
    ),
    "search": (
        '<circle cx="11" cy="11" r="7"/>'
        '<line x1="20" y1="20" x2="16.2" y2="16.2"/>'
    ),
    "dedupe": (
        '<polygon points="12 3 3 8 12 13 21 8 12 3"/>'
        '<polyline points="3 13 12 18 21 13"/>'
        '<polyline points="3 17.5 12 22 21 17.5"/>'
    ),
    "account": (
        '<circle cx="12" cy="8" r="4"/>'
        '<path d="M4 20c1.6-3.8 4.8-5.5 8-5.5s6.4 1.7 8 5.5"/>'
    ),
    "theme_dark": (
        '<path d="M20.5 14.5A8.5 8.5 0 1 1 9.5 3.5a6.5 6.5 0 0 0 11 11z"/>'
    ),
    "theme_light": (
        '<circle cx="12" cy="12" r="4"/>'
        '<line x1="12" y1="2" x2="12" y2="4.5"/>'
        '<line x1="12" y1="19.5" x2="12" y2="22"/>'
        '<line x1="4.9" y1="4.9" x2="6.7" y2="6.7"/>'
        '<line x1="17.3" y1="17.3" x2="19.1" y2="19.1"/>'
        '<line x1="2" y1="12" x2="4.5" y2="12"/>'
        '<line x1="19.5" y1="12" x2="22" y2="12"/>'
        '<line x1="4.9" y1="19.1" x2="6.7" y2="17.3"/>'
        '<line x1="17.3" y1="6.7" x2="19.1" y2="4.9"/>'
    ),
    "panel_right": (
        '<rect x="3" y="4" width="18" height="16" rx="2"/>'
        '<line x1="15" y1="4" x2="15" y2="20"/>'
    ),
    "check": (
        '<polyline points="20 6 9 17 4 12"/>'
    ),
    "alert": (
        '<circle cx="12" cy="12" r="9"/>'
        '<line x1="12" y1="8" x2="12" y2="12.5"/>'
        '<circle cx="12" cy="16" r="0.8" fill="currentColor"/>'
    ),
    "clock": (
        '<circle cx="12" cy="12" r="9"/>'
        '<polyline points="12 7 12 12 15.5 14"/>'
    ),
    "close": (
        '<line x1="6" y1="6" x2="18" y2="18"/>'
        '<line x1="18" y1="6" x2="6" y2="18"/>'
    ),
    "sort": (
        '<line x1="3" y1="6" x2="21" y2="6"/>'
        '<line x1="3" y1="12" x2="15" y2="12"/>'
        '<line x1="3" y1="18" x2="9" y2="18"/>'
    ),
    "external_link": (
        '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>'
        '<polyline points="15 3 21 3 21 9"/>'
        '<line x1="10" y1="14" x2="21" y2="3"/>'
    ),
    "shield": (
        '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>'
        '<line x1="9" y1="9" x2="15" y2="15"/>'
        '<line x1="15" y1="9" x2="9" y2="15"/>'
    ),
    "sliders": (
        '<line x1="4" y1="7" x2="20" y2="7"/>'
        '<circle cx="9" cy="7" r="2"/>'
        '<line x1="4" y1="12" x2="20" y2="12"/>'
        '<circle cx="15" cy="12" r="2"/>'
        '<line x1="4" y1="17" x2="20" y2="17"/>'
        '<circle cx="10" cy="17" r="2"/>'
    ),
    "music_note": (
        '<path d="M9 18V6l10-2v12"/>'
        '<circle cx="6.5" cy="18" r="2.5"/>'
        '<circle cx="16.5" cy="16" r="2.5"/>'
    ),
    "play": (
        '<polygon points="6 4 20 12 6 20 6 4"/>'
    ),
}


def _current_dpr() -> float:
    app = QGuiApplication.instance()
    if app is not None and app.primaryScreen() is not None:
        return max(1.0, float(app.primaryScreen().devicePixelRatio()))
    return 2.0


@lru_cache(maxsize=256)
def _render_pixmap(name: str, color: str, size: int, dpr_bucket: int) -> QPixmap:
    dpr = dpr_bucket / 100.0
    body = _SVG_PATHS.get(name, _SVG_PATHS["playlist"])
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="1.9" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixel_size = max(1, round(size * dpr))
    pixmap = QPixmap(pixel_size, pixel_size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, pixel_size, pixel_size))
    painter.end()
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


def icon(name: str, color: str, size: int = 18) -> QIcon:
    """Return a crisp HiDPI QIcon rendered at the display's native devicePixelRatio."""
    dpr_bucket = round(_current_dpr() * 100)
    return QIcon(_render_pixmap(name, color, size, dpr_bucket))


@lru_cache(maxsize=16)
def checkmark_svg_url(color: str) -> str:
    """Write a crisp Material 3 checkmark SVG to temp cache and return its QSS-safe file path."""
    safe_color = color.lstrip("#").replace("/", "_")
    cache_dir = Path(tempfile.gettempdir()) / "ytm_playlist_studio_icons"
    cache_dir.mkdir(parents=True, exist_ok=True)
    svg_path = cache_dir / f"check_{safe_color}.svg"
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 18 18" fill="none">'
        f'<path d="M4 9.3L7.3 12.6L14 5.6" stroke="{color}" stroke-width="2.2" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
        "</svg>"
    )
    svg_path.write_text(svg, encoding="utf-8")
    return svg_path.as_posix()


@lru_cache(maxsize=16)
def chevron_down_svg_url(color: str) -> str:
    """Write a crisp downward chevron SVG for QComboBox dropdown indicators."""
    safe_color = color.lstrip("#").replace("/", "_")
    cache_dir = Path(tempfile.gettempdir()) / "ytm_playlist_studio_icons"
    cache_dir.mkdir(parents=True, exist_ok=True)
    svg_path = cache_dir / f"chevron_down_{safe_color}.svg"
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="none">'
        f'<path d="M4.2 6.2L8 10L11.8 6.2" stroke="{color}" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
        "</svg>"
    )
    svg_path.write_text(svg, encoding="utf-8")
    return svg_path.as_posix()
