"""Modal dialogs for auth, transfers, global search, top artists, and cleanup tools."""

from ytm_manager.ui.dialogs.artists_dialog import ArtistsDialog
from ytm_manager.ui.dialogs.auth_dialog import AuthDialog
from ytm_manager.ui.dialogs.duplicates_dialog import DuplicatesDialog
from ytm_manager.ui.dialogs.global_search_dialog import GlobalSearchDialog
from ytm_manager.ui.dialogs.ru_filter_dialog import RuFilterDialog
from ytm_manager.ui.dialogs.transfer_dialog import (
    EditPlaylistDialog,
    NewPlaylistDialog,
    TransferTracksDialog,
)
from ytm_manager.ui.dialogs.unavailable_dialog import UnavailableTracksDialog

__all__ = [
    "ArtistsDialog",
    "AuthDialog",
    "DuplicatesDialog",
    "EditPlaylistDialog",
    "GlobalSearchDialog",
    "NewPlaylistDialog",
    "RuFilterDialog",
    "TransferTracksDialog",
    "UnavailableTracksDialog",
]
