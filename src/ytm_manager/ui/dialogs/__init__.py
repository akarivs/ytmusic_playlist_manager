"""Modal dialogs for account setup, track transfers, new playlists, and deduplication."""

from ytm_manager.ui.dialogs.auth_dialog import AuthDialog
from ytm_manager.ui.dialogs.duplicates_dialog import DuplicatesDialog
from ytm_manager.ui.dialogs.ru_filter_dialog import RuFilterDialog
from ytm_manager.ui.dialogs.transfer_dialog import NewPlaylistDialog, TransferTracksDialog

__all__ = [
    "AuthDialog",
    "DuplicatesDialog",
    "NewPlaylistDialog",
    "RuFilterDialog",
    "TransferTracksDialog",
]
