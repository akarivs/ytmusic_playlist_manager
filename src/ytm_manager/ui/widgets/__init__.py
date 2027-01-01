"""Primary composite widgets forming the three-pane Material 3 workspace."""

from __future__ import annotations

from typing import Any

__all__ = [
    "CheckableListWidget",
    "ElidedLabel",
    "MainWindow",
    "PlaylistSidebar",
    "SyncActivityPanel",
    "YouTubeMusicWebWindow",
]


def __getattr__(name: str) -> Any:
    """Lazy re-exports avoid circular imports when dialogs import primitive widgets."""
    if name == "CheckableListWidget":
        from ytm_manager.ui.widgets.checkable_list import CheckableListWidget

        return CheckableListWidget
    if name == "ElidedLabel":
        from ytm_manager.ui.widgets.elided_label import ElidedLabel

        return ElidedLabel
    if name == "MainWindow":
        from ytm_manager.ui.widgets.main_window import MainWindow

        return MainWindow
    if name == "PlaylistSidebar":
        from ytm_manager.ui.widgets.sidebar import PlaylistSidebar

        return PlaylistSidebar
    if name == "SyncActivityPanel":
        from ytm_manager.ui.widgets.sync_panel import SyncActivityPanel

        return SyncActivityPanel
    if name == "YouTubeMusicWebWindow":
        from ytm_manager.ui.widgets.web_player_window import YouTubeMusicWebWindow

        return YouTubeMusicWebWindow
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
