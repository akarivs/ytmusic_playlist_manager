"""Primary composite widgets forming the three-pane Material 3 workspace."""

from ytm_manager.ui.widgets.main_window import MainWindow
from ytm_manager.ui.widgets.sidebar import PlaylistSidebar
from ytm_manager.ui.widgets.sync_panel import SyncActivityPanel
from ytm_manager.ui.widgets.web_player_window import YouTubeMusicWebWindow

__all__ = ["MainWindow", "PlaylistSidebar", "SyncActivityPanel", "YouTubeMusicWebWindow"]
