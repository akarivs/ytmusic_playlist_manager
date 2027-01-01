"""Asynchronous HiDPI thumbnail fetcher with in-memory LRU and persistent disk cache."""

from __future__ import annotations

import contextlib
import hashlib
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QObject, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from ytm_manager.ui.design.icons import icon


def _current_dpr() -> float:
    app = QGuiApplication.instance()
    if app is not None and app.primaryScreen() is not None:
        return max(1.0, float(app.primaryScreen().devicePixelRatio()))
    return 2.0


def _make_rounded_pixmap(image: QImage, size: int, radius: float, dpr: float) -> QPixmap:
    """Center-crop and scale QImage to crisp HiDPI square with rounded corners."""
    px = max(1, round(size * dpr))
    scaled = image.scaled(
        px,
        px,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    # Center-crop if non-square (e.g. 16:9 YouTube video thumbnail)
    if scaled.width() != px or scaled.height() != px:
        x = max(0, (scaled.width() - px) // 2)
        y = max(0, (scaled.height() - px) // 2)
        scaled = scaled.copy(x, y, px, px)

    canvas = QPixmap(px, px)
    canvas.fill(Qt.GlobalColor.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    path = QPainterPath()
    r = radius * dpr
    path.addRoundedRect(QRectF(0, 0, px, px), r, r)
    painter.setClipPath(path)
    painter.drawImage(0, 0, scaled)
    painter.end()

    canvas.setDevicePixelRatio(dpr)
    return canvas


class ThumbnailCache(QObject):
    """Non-blocking track cover art cache backed by disk + bounded in-memory LRU."""

    thumbnail_ready = Signal(str)

    MAX_MEMORY_ITEMS = 600
    MAX_CONCURRENT_REQUESTS = 6

    def __init__(self, cache_dir: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._cache_dir = cache_dir
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._nam = QNetworkAccessManager(self)
        self._mem: OrderedDict[tuple[str, int], QPixmap] = OrderedDict()
        self._placeholder_cache: dict[tuple[str, str, int], QPixmap] = {}
        self._inflight: set[str] = set()
        self._failed: set[str] = set()
        self._queue: list[str] = []

    def get(self, url: str, size: int = 32, radius: float = 4.0) -> QPixmap | None:
        """Return cached rounded QPixmap immediately, or schedule background download."""
        if not url:
            return None

        key = (url, size)
        cached = self._mem.get(key)
        if cached is not None:
            self._mem.move_to_end(key)
            return cached

        disk_path = self._disk_path(url)
        if disk_path.exists():
            img = QImage(str(disk_path))
            if not img.isNull():
                pix = _make_rounded_pixmap(img, size, radius, _current_dpr())
                self._put_mem(key, pix)
                return pix
            disk_path.unlink(missing_ok=True)

        if url not in self._inflight and url not in self._failed and url not in self._queue:
            self._queue.append(url)
            self._pump_queue()
        return None

    def placeholder(self, bg_color: str, fg_color: str, size: int = 32) -> QPixmap:
        """Return a crisp Material 3 tonal placeholder cover square."""
        key = (bg_color, fg_color, size)
        cached = self._placeholder_cache.get(key)
        if cached is not None:
            return cached

        dpr = _current_dpr()
        px = max(1, round(size * dpr))
        canvas = QPixmap(px, px)
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        r = 4.0 * dpr
        path.addRoundedRect(QRectF(0, 0, px, px), r, r)
        painter.fillPath(path, QColor(bg_color))

        ic_size = max(12, round(size * 0.5))
        ic_px = round(ic_size * dpr)
        offset = (px - ic_px) // 2
        icon("music_note", fg_color, ic_size).paint(painter, offset, offset, ic_px, ic_px)
        painter.end()
        canvas.setDevicePixelRatio(dpr)
        self._placeholder_cache[key] = canvas
        return canvas

    def _disk_path(self, url: str) -> Path:
        digest = hashlib.sha1(url.encode("utf-8"), usedforsecurity=False).hexdigest()
        return self._cache_dir / f"{digest}.img"

    def _put_mem(self, key: tuple[str, int], pix: QPixmap) -> None:
        self._mem[key] = pix
        self._mem.move_to_end(key)
        while len(self._mem) > self.MAX_MEMORY_ITEMS:
            self._mem.popitem(last=False)

    def _pump_queue(self) -> None:
        while self._queue and len(self._inflight) < self.MAX_CONCURRENT_REQUESTS:
            url = self._queue.pop(0)
            if url in self._inflight or url in self._failed:
                continue
            self._inflight.add(url)
            req = QNetworkRequest(QUrl(url))
            req.setAttribute(
                QNetworkRequest.Attribute.RedirectPolicyAttribute,
                QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
            )
            reply = self._nam.get(req)
            reply.finished.connect(lambda r=reply, u=url: self._on_reply_finished(r, u))

    def _on_reply_finished(self, reply: QNetworkReply, url: str) -> None:
        self._inflight.discard(url)
        try:
            if reply.error() == QNetworkReply.NetworkError.NoError:
                raw = bytes(reply.readAll().data())
                img = QImage.fromData(raw)
                if not img.isNull():
                    with contextlib.suppress(OSError):
                        self._disk_path(url).write_bytes(raw)
                    self.thumbnail_ready.emit(url)
                else:
                    self._failed.add(url)
            else:
                self._failed.add(url)
        finally:
            reply.deleteLater()
            self._pump_queue()
