#!/usr/bin/env python3
"""Render packaging/ytm-playlist-studio.svg into PNG (Linux) and multi-size ICO (Windows)."""

from __future__ import annotations

import os
import struct
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402


def _render_png_bytes(svg_path: Path, size: int) -> bytes:
    renderer = QSvgRenderer(str(svg_path))
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()

    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def _write_ico(out_path: Path, png_by_size: list[tuple[int, bytes]]) -> None:
    """Write a standard multi-resolution ICO file embedding PNG payloads (Vista+/Win10/11)."""
    count = len(png_by_size)
    header = struct.pack("<HHH", 0, 1, count)
    entries = bytearray()
    offset = 6 + 16 * count
    blobs = bytearray()

    for size, data in png_by_size:
        dim = 0 if size >= 256 else size
        entries.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset))
        blobs.extend(data)
        offset += len(data)

    out_path.write_bytes(header + bytes(entries) + bytes(blobs))


def main() -> None:
    app = QGuiApplication([])
    root = Path(__file__).resolve().parent
    svg_path = root / "ytm-playlist-studio.svg"

    sizes = [16, 32, 48, 64, 128, 256]
    rendered = [(sz, _render_png_bytes(svg_path, sz)) for sz in sizes]

    (root / "ytm-playlist-studio.png").write_bytes(rendered[-1][1])
    _write_ico(root / "ytm-playlist-studio.ico", rendered)
    print(f"Generated {root / 'ytm-playlist-studio.png'} and {root / 'ytm-playlist-studio.ico'}")
    app.quit()


if __name__ == "__main__":
    main()
