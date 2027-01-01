"""Application bootstrap: HiDPI setup, logging, DI wiring, and Qt event loop."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path


def _isolate_external_qt_libs() -> None:
    """Ensure external Qt libs in LD_LIBRARY_PATH never shadow PySide6's bundled Qt runtime."""
    if getattr(sys, "frozen", False) or sys.platform != "linux":
        return
    if os.environ.get("_YTM_STUDIO_LD_ISOLATED") == "1":
        return
    ld_path = os.environ.get("LD_LIBRARY_PATH", "")
    if not ld_path:
        return
    parts = [p for p in ld_path.split(":") if p]
    filtered = [p for p in parts if "qt" not in p.lower()]
    if len(filtered) != len(parts):
        env = os.environ.copy()
        env["_YTM_STUDIO_LD_ISOLATED"] = "1"
        if filtered:
            env["LD_LIBRARY_PATH"] = ":".join(filtered)
        else:
            env.pop("LD_LIBRARY_PATH", None)
        os.execve(sys.executable, [sys.executable, *sys.argv], env)


_isolate_external_qt_libs()

from PySide6.QtCore import QCoreApplication, Qt  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ytm_manager import __app_name__, __version__  # noqa: E402
from ytm_manager.config.settings import load_settings, save_settings  # noqa: E402
from ytm_manager.domain.exceptions import AuthError  # noqa: E402
from ytm_manager.infrastructure.logging_setup import configure_logging  # noqa: E402
from ytm_manager.infrastructure.storage.repository import PlaylistRepository  # noqa: E402
from ytm_manager.infrastructure.youtube.client import YTMusicProvider  # noqa: E402
from ytm_manager.infrastructure.youtube.demo_provider import DemoMusicProvider  # noqa: E402
from ytm_manager.infrastructure.youtube.protocol import MusicProvider  # noqa: E402
from ytm_manager.ui.widgets.main_window import MainWindow  # noqa: E402

logger = logging.getLogger(__name__)


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="ytm-studio", description=__app_name__)
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Start directly in isolated Demo Sandbox mode (no YouTube Music account needed).",
    )
    parser.add_argument(
        "--scale",
        type=float,
        choices=[1.0, 1.15, 1.25, 1.5],
        default=None,
        help="Override UI scale factor for high-DPI displays.",
    )
    return parser.parse_args(argv)


def _resolve_initial_provider(settings_demo: bool, auth_path: Path) -> MusicProvider | None:
    if settings_demo:
        return DemoMusicProvider()
    if auth_path.exists():
        try:
            return YTMusicProvider(auth_path)
        except AuthError as exc:
            logger.warning("Saved auth file could not be loaded: %s", exc)
    return None


def main(argv: list[str] | None = None) -> int:
    """Launch the PySide6 desktop application."""
    args = _parse_args(sys.argv[1:] if argv is None else argv)

    # Critical for crisp fractional scaling on 4K / HiDPI Linux, Windows, and macOS displays
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    if sys.platform == "linux" and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
        try:
            from PySide6.QtQuick import QQuickWindow, QSGRendererInterface

            QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.OpenGL)
        except Exception:
            pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication([sys.argv[0]])
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")

    # Configure clean sans-serif base font with logical point size
    base_font = QFont()
    base_font.setFamilies(["Google Sans", "Inter", "Noto Sans", "Segoe UI", "Ubuntu", "sans-serif"])
    base_font.setPointSizeF(10.0)
    app.setFont(base_font)

    settings = load_settings()
    if args.demo:
        settings.demo_mode = True
    if args.scale is not None:
        settings.ui_scale = args.scale
        save_settings(settings)

    configure_logging(settings.log_dir)
    logger.info(
        "Starting %s v%s (demo=%s, scale=%s)",
        __app_name__,
        __version__,
        settings.demo_mode,
        settings.ui_scale,
    )

    repository = PlaylistRepository(settings.db_path)
    provider = _resolve_initial_provider(settings.demo_mode, settings.resolved_auth_path)

    window = MainWindow(settings=settings, repository=repository, provider=provider)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
