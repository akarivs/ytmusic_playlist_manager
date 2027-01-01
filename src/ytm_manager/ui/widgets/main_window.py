"""Main three-pane Material Design 3 application window."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QItemSelectionModel, QPoint, QSize, Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QStatusBar,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.config.settings import AppSettings, LanguageMode, ThemeMode, save_settings
from ytm_manager.domain.exceptions import AuthError, YtmManagerError
from ytm_manager.domain.models import Playlist, PlaylistSortMode, PlaylistTrack, TrackSyncState
from ytm_manager.domain.ru_filter import load_ru_rules
from ytm_manager.infrastructure.storage.repository import PlaylistRepository
from ytm_manager.infrastructure.youtube.client import YTMusicProvider
from ytm_manager.infrastructure.youtube.demo_provider import DemoMusicProvider
from ytm_manager.infrastructure.youtube.protocol import MusicProvider
from ytm_manager.services.export_service import (
    export_library_csv,
    export_library_json,
    export_playlist_csv,
    export_playlist_json,
)
from ytm_manager.services.playlist_service import PlaylistService
from ytm_manager.services.sync_service import PushReport, SyncService
from ytm_manager.ui.delegates.status_delegate import (
    PlaylistMembershipDelegate,
    SyncStatusDelegate,
)
from ytm_manager.ui.design.icons import icon
from ytm_manager.ui.design.stylesheet import build_stylesheet
from ytm_manager.ui.design.tokens import DesignTokens, get_tokens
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
from ytm_manager.ui.i18n import get_language, set_language, tr
from ytm_manager.ui.models.track_model import (
    ROW_ID_ROLE,
    TRACK_ROLE,
    TrackFilterProxyModel,
    TrackTableModel,
)
from ytm_manager.ui.widgets.sidebar import PlaylistSidebar
from ytm_manager.ui.widgets.sync_panel import SyncActivityPanel
from ytm_manager.ui.workers import BackgroundTaskManager

logger = logging.getLogger(__name__)


def build_youtube_music_url(video_id: str, playlist_id: str | None = None) -> str:
    """Build official YouTube Music watch URL for opening in the player or browser."""
    base = f"https://music.youtube.com/watch?v={video_id}"
    if playlist_id and not playlist_id.startswith("PL_DEMO_"):
        return f"{base}&list={playlist_id}"
    return base


class MainWindow(QMainWindow):
    """Primary desktop window coordinating playlists, bulk edits, tools, and live server sync."""

    def __init__(
        self,
        settings: AppSettings,
        repository: PlaylistRepository,
        provider: MusicProvider | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        set_language(settings.language)
        self._tokens: DesignTokens = get_tokens(settings.theme, settings.ui_scale)
        self._repo = repository
        self._playlist_service = PlaylistService(repository)
        self._sync_service: SyncService | None = (
            SyncService(repository, provider) if provider is not None else None
        )
        self._tasks = BackgroundTaskManager(self)
        self._web_player: Any = None
        self._busy = False
        self._active_playlist_id: str | None = settings.last_playlist_id or None

        self.setWindowTitle("YTM Playlist Studio")
        self.setMinimumSize(self._tokens.px(1140), self._tokens.px(680))

        self._build_ui()
        self._bind_shortcuts()
        self._apply_design_tokens(self._tokens)
        self._restore_window_state()
        self._retranslate_ui()

        if provider is not None:
            self._sidebar.set_provider_name(provider.provider_name)
        self._demo_banner.setVisible(self._settings.demo_mode)

        self._reload_ui_from_cache()
        if self._sync_service is not None and not self._playlist_service.list_playlists():
            self._on_pull_all()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        root_widget = QWidget()
        root_vbox = QVBoxLayout(root_widget)
        root_vbox.setContentsMargins(0, 0, 0, 0)
        root_vbox.setSpacing(0)

        # Optional Demo Mode Notice Banner
        self._demo_banner = QFrame()
        self._demo_banner.setObjectName("demoBanner")
        banner_layout = QHBoxLayout(self._demo_banner)
        banner_layout.setContentsMargins(
            self._tokens.space_4,
            self._tokens.space_2,
            self._tokens.space_4,
            self._tokens.space_2,
        )
        self._demo_banner_lbl = QLabel()
        self._demo_banner_lbl.setObjectName("demoBannerLabel")
        banner_layout.addWidget(self._demo_banner_lbl)
        banner_layout.addStretch(1)
        self._connect_real_btn = QPushButton()
        self._connect_real_btn.setObjectName("smallActionButton")
        self._connect_real_btn.clicked.connect(self._open_auth_dialog)
        banner_layout.addWidget(self._connect_real_btn)
        root_vbox.addWidget(self._demo_banner)

        # Linear progress bar shown during network sync
        self._progress_bar = QProgressBar()
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setVisible(False)
        root_vbox.addWidget(self._progress_bar)

        # 3-Pane Workspace Splitter
        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setChildrenCollapsible(False)

        # 1) Left Sidebar
        self._sidebar = PlaylistSidebar(self._tokens)
        self._sidebar.playlist_selected.connect(self._on_playlist_selected)
        self._sidebar.pull_all_requested.connect(self._on_pull_all)
        self._sidebar.create_playlist_requested.connect(self._on_create_playlist)
        self._sidebar.global_search_requested.connect(self._on_open_global_search)
        self._sidebar.edit_playlist_requested.connect(self._on_edit_playlist)
        self._sidebar.export_playlist_requested.connect(self._on_export_playlist)
        self._sidebar.delete_playlist_requested.connect(self._on_delete_playlist)
        self._sidebar.account_requested.connect(self._open_auth_dialog)
        self._sidebar.theme_toggle_requested.connect(self._on_toggle_theme)
        self._sidebar.language_toggle_requested.connect(self._on_toggle_language)
        self._sidebar.scale_changed.connect(self._on_scale_changed)
        self._splitter.addWidget(self._sidebar)

        # 2) Center Track Workspace
        self._splitter.addWidget(self._build_center_workspace())

        # 3) Right Sync Activity Drawer
        self._sync_panel = SyncActivityPanel(
            self._tokens,
            auto_sync=self._settings.auto_sync,
        )
        self._sync_panel.sync_now_requested.connect(self._on_push_pending)
        self._sync_panel.retry_all_requested.connect(self._on_retry_all_failed)
        self._sync_panel.retry_op_requested.connect(self._on_retry_single_op)
        self._sync_panel.discard_op_requested.connect(self._on_discard_single_op)
        self._sync_panel.discard_all_requested.connect(self._on_discard_all_pending)
        self._sync_panel.clear_history_requested.connect(self._on_clear_history)
        self._sync_panel.auto_sync_toggled.connect(self._on_auto_sync_toggled)
        self._sync_panel.setVisible(self._settings.show_sync_drawer)
        self._splitter.addWidget(self._sync_panel)

        self._splitter.setStretchFactor(0, 0)
        self._splitter.setStretchFactor(1, 1)
        self._splitter.setStretchFactor(2, 0)

        root_vbox.addWidget(self._splitter, 1)
        self.setCentralWidget(root_widget)

        # Status Bar
        self._status_bar = QStatusBar()
        self.setStatusBar(self._status_bar)
        self._status_bar.showMessage(tr("ready"))

    def _build_center_workspace(self) -> QWidget:
        t = self._tokens
        container = QWidget()
        vbox = QVBoxLayout(container)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)

        # Header Strip
        self._workspace_header = QFrame()
        self._workspace_header.setObjectName("workspaceHeader")
        self._header_layout = QHBoxLayout(self._workspace_header)

        title_col = QVBoxLayout()
        title_col.setSpacing(t.space_1)
        self._playlist_title_lbl = QLabel()
        self._playlist_title_lbl.setObjectName("headlineTitle")
        title_col.addWidget(self._playlist_title_lbl)

        self._playlist_meta_lbl = QLabel()
        self._playlist_meta_lbl.setObjectName("mutedText")
        title_col.addWidget(self._playlist_meta_lbl)
        self._header_layout.addLayout(title_col, 1)

        self._sort_btn = QPushButton()
        self._sort_btn.clicked.connect(self._on_open_sort_menu)
        self._header_layout.addWidget(self._sort_btn)

        self._refresh_pl_btn = QPushButton()
        self._refresh_pl_btn.clicked.connect(self._on_refresh_current_playlist)
        self._header_layout.addWidget(self._refresh_pl_btn)

        self._ru_filter_btn = QPushButton()
        self._ru_filter_btn.clicked.connect(self._on_open_ru_filter)
        self._header_layout.addWidget(self._ru_filter_btn)

        self._tools_btn = QPushButton()
        self._tools_btn.clicked.connect(self._on_open_tools_menu)
        self._header_layout.addWidget(self._tools_btn)

        self._toggle_drawer_btn = QPushButton()
        self._toggle_drawer_btn.setObjectName("iconButton")
        self._toggle_drawer_btn.setCheckable(True)
        self._toggle_drawer_btn.setChecked(self._settings.show_sync_drawer)
        self._toggle_drawer_btn.toggled.connect(self._on_toggle_drawer)
        self._header_layout.addWidget(self._toggle_drawer_btn)

        vbox.addWidget(self._workspace_header)

        # Toolbar Strip (Search + Segmented Filter Control)
        self._toolbar_strip = QFrame()
        self._toolbar_strip.setObjectName("toolbarStrip")
        self._toolbar_layout = QHBoxLayout(self._toolbar_strip)

        self._track_search = QLineEdit()
        self._track_search.setObjectName("searchField")
        self._track_search.setClearButtonEnabled(True)
        self._track_search.textChanged.connect(self._on_search_changed)
        self._toolbar_layout.addWidget(self._track_search, 1)

        self._filter_frame = QFrame()
        self._filter_frame.setObjectName("filterGroup")
        filter_layout = QHBoxLayout(self._filter_frame)
        filter_layout.setContentsMargins(t.px(3), t.px(3), t.px(3), t.px(3))
        filter_layout.setSpacing(t.px(2))

        self._filter_group = QButtonGroup(self)
        self._filter_group.setExclusive(True)
        self._filter_chips: dict[str, QPushButton] = {}
        for key in ("all", "unassigned", "assigned", "unavailable", "pending", "failed", "synced"):
            chip = QPushButton()
            chip.setObjectName("chipButton")
            chip.setCheckable(True)
            chip.setChecked(key == "all")
            if key in ("unassigned", "assigned", "unavailable"):
                chip.setVisible(False)
            chip.clicked.connect(lambda _=False, k=key: self._on_filter_chip_clicked(k))
            self._filter_group.addButton(chip)
            self._filter_chips[key] = chip
            filter_layout.addWidget(chip)

        self._toolbar_layout.addWidget(self._filter_frame)
        vbox.addWidget(self._toolbar_strip)

        # Contextual Bulk Selection Bar
        self._selection_bar_wrapper = QWidget()
        self._selection_wrapper_layout = QVBoxLayout(self._selection_bar_wrapper)
        self._selection_bar = QFrame()
        self._selection_bar.setObjectName("selectionBar")
        self._selection_layout = QHBoxLayout(self._selection_bar)

        self._selection_lbl = QLabel()
        self._selection_lbl.setObjectName("selectionLabel")
        self._selection_layout.addWidget(self._selection_lbl)
        self._selection_layout.addStretch(1)

        self._open_ytm_btn = QPushButton()
        self._open_ytm_btn.setObjectName("tonalButton")
        self._open_ytm_btn.clicked.connect(self._on_open_selected_in_browser)
        self._selection_layout.addWidget(self._open_ytm_btn)

        self._move_btn = QPushButton()
        self._move_btn.setObjectName("tonalButton")
        self._move_btn.clicked.connect(lambda: self._on_transfer_selected("move"))
        self._selection_layout.addWidget(self._move_btn)

        self._copy_btn = QPushButton()
        self._copy_btn.setObjectName("tonalButton")
        self._copy_btn.clicked.connect(lambda: self._on_transfer_selected("copy"))
        self._selection_layout.addWidget(self._copy_btn)

        self._delete_btn = QPushButton()
        self._delete_btn.setObjectName("dangerTonalButton")
        self._delete_btn.clicked.connect(self._on_delete_selected)
        self._selection_layout.addWidget(self._delete_btn)

        self._undo_sel_btn = QPushButton()
        self._undo_sel_btn.setObjectName("textButton")
        self._undo_sel_btn.clicked.connect(self._on_discard_selected)
        self._selection_layout.addWidget(self._undo_sel_btn)

        self._clear_sel_btn = QPushButton()
        self._clear_sel_btn.setObjectName("iconButton")
        self._clear_sel_btn.clicked.connect(self._clear_selection)
        self._selection_layout.addWidget(self._clear_sel_btn)

        self._selection_wrapper_layout.addWidget(self._selection_bar)
        self._selection_bar_wrapper.setVisible(False)
        vbox.addWidget(self._selection_bar_wrapper)

        # Empty State Onboarding Card
        self._empty_card = self._build_empty_state()
        vbox.addWidget(self._empty_card)

        # Initial Library Loading Card
        self._loading_card = self._build_loading_state()
        self._loading_card.setVisible(False)
        vbox.addWidget(self._loading_card)

        # Track Table
        self._track_model = TrackTableModel(self._tokens, self)
        self._proxy_model = TrackFilterProxyModel(self)
        self._proxy_model.setSourceModel(self._track_model)

        self._membership_delegate = PlaylistMembershipDelegate(self._tokens, self)
        self._status_delegate = SyncStatusDelegate(self._tokens, self)

        self._table = QTableView()
        self._table.setObjectName("trackTable")
        self._table.setModel(self._proxy_model)
        self._table.setItemDelegateForColumn(
            TrackTableModel.COL_PLAYLISTS, self._membership_delegate
        )
        self._table.setItemDelegateForColumn(TrackTableModel.COL_STATUS, self._status_delegate)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._table.setAlternatingRowColors(False)
        self._table.setShowGrid(False)
        self._table.setSortingEnabled(True)
        self._table.sortByColumn(TrackTableModel.COL_INDEX, Qt.SortOrder.AscendingOrder)
        self._table.setWordWrap(False)
        self._table.verticalHeader().setVisible(False)
        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._on_table_context_menu)
        self._table.doubleClicked.connect(self._on_table_double_clicked)
        self._table.selectionModel().selectionChanged.connect(self._on_selection_changed)

        header = self._table.horizontalHeader()
        header.setHighlightSections(False)
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(self._tokens.px(44))
        header.setSectionResizeMode(TrackTableModel.COL_INDEX, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(TrackTableModel.COL_TITLE, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(TrackTableModel.COL_ARTIST, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(TrackTableModel.COL_ALBUM, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(
            TrackTableModel.COL_PLAYLISTS, QHeaderView.ResizeMode.Interactive
        )
        header.setSectionResizeMode(TrackTableModel.COL_DURATION, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(TrackTableModel.COL_STATUS, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnHidden(TrackTableModel.COL_PLAYLISTS, True)

        vbox.addWidget(self._table, 1)
        return container

    def _build_empty_state(self) -> QWidget:
        t = self._tokens
        wrapper = QWidget()
        v = QVBoxLayout(wrapper)
        v.addStretch(1)

        card = QFrame()
        card.setObjectName("surfaceCard")
        card.setMaximumWidth(t.px(520))
        cl = QVBoxLayout(card)
        cl.setContentsMargins(t.space_6, t.space_6, t.space_6, t.space_6)
        cl.setSpacing(t.space_3)

        self._welcome_heading = QLabel()
        self._welcome_heading.setObjectName("headlineTitle")
        cl.addWidget(self._welcome_heading)

        self._welcome_desc = QLabel()
        self._welcome_desc.setObjectName("mutedText")
        self._welcome_desc.setWordWrap(True)
        cl.addWidget(self._welcome_desc)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(t.space_2)

        self._welcome_connect_btn = QPushButton()
        self._welcome_connect_btn.setObjectName("primaryButton")
        self._welcome_connect_btn.clicked.connect(self._open_auth_dialog)
        btn_row.addWidget(self._welcome_connect_btn)

        self._welcome_demo_btn = QPushButton()
        self._welcome_demo_btn.setObjectName("tonalButton")
        self._welcome_demo_btn.clicked.connect(self._activate_demo_mode)
        btn_row.addWidget(self._welcome_demo_btn)
        btn_row.addStretch(1)
        cl.addLayout(btn_row)

        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(card)
        h.addStretch(1)
        v.addLayout(h)
        v.addStretch(1)
        return wrapper

    def _build_loading_state(self) -> QWidget:
        t = self._tokens
        wrapper = QWidget()
        v = QVBoxLayout(wrapper)
        v.addStretch(1)

        card = QFrame()
        card.setObjectName("surfaceCard")
        card.setMinimumWidth(t.px(440))
        card.setMaximumWidth(t.px(520))
        cl = QVBoxLayout(card)
        cl.setContentsMargins(t.space_6, t.space_6, t.space_6, t.space_6)
        cl.setSpacing(t.space_3)

        self._loading_title_lbl = QLabel()
        self._loading_title_lbl.setObjectName("headlineTitle")
        cl.addWidget(self._loading_title_lbl)

        self._loading_step_lbl = QLabel()
        self._loading_step_lbl.setObjectName("mutedText")
        self._loading_step_lbl.setWordWrap(True)
        cl.addWidget(self._loading_step_lbl)

        self._loading_progress_bar = QProgressBar()
        self._loading_progress_bar.setTextVisible(False)
        self._loading_progress_bar.setRange(0, 0)
        cl.addWidget(self._loading_progress_bar)

        self._loading_hint_lbl = QLabel()
        self._loading_hint_lbl.setObjectName("captionText")
        self._loading_hint_lbl.setWordWrap(True)
        cl.addWidget(self._loading_hint_lbl)

        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(card)
        h.addStretch(1)
        v.addLayout(h)
        v.addStretch(1)
        return wrapper

    def _bind_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+F"), self, self._track_search.setFocus)
        QShortcut(QKeySequence("Ctrl+Shift+F"), self, self._on_open_global_search)
        QShortcut(QKeySequence("Ctrl+S"), self, self._on_push_pending)
        QShortcut(QKeySequence("Ctrl+R"), self, self._on_refresh_current_playlist)
        QShortcut(QKeySequence("Delete"), self._table, self._on_delete_selected)
        QShortcut(QKeySequence("Return"), self._table, self._on_open_selected_in_browser)
        QShortcut(QKeySequence("Ctrl+Z"), self, self._on_discard_selected)
        QShortcut(QKeySequence("Ctrl++"), self, lambda: self._step_scale(1))
        QShortcut(QKeySequence("Ctrl+="), self, lambda: self._step_scale(1))
        QShortcut(QKeySequence("Ctrl+-"), self, lambda: self._step_scale(-1))

    # ------------------------------------------------------------------
    # Window State Persistence
    # ------------------------------------------------------------------

    def _restore_window_state(self) -> None:
        w = self._settings.window_width or self._tokens.px(1440)
        h = self._settings.window_height or self._tokens.px(880)
        self.resize(max(self.minimumWidth(), w), max(self.minimumHeight(), h))

        if len(self._settings.splitter_sizes) == 3:
            self._splitter.setSizes(self._settings.splitter_sizes)
        else:
            self._splitter.setSizes([
                self._tokens.px(268),
                self._tokens.px(832),
                self._tokens.px(340),
            ])

        for col_key, width in self._settings.column_widths.items():
            try:
                col_idx = int(col_key)
                if 0 <= col_idx < self._track_model.columnCount():
                    self._table.setColumnWidth(col_idx, width)
            except ValueError:
                continue

    def _persist_window_state(self) -> None:
        self._settings.window_width = self.width()
        self._settings.window_height = self.height()
        sizes = self._splitter.sizes()
        if len(sizes) == 3 and all(s > 0 for s in sizes):
            self._settings.splitter_sizes = sizes
        col_widths: dict[str, int] = {}
        for col in (
            TrackTableModel.COL_ARTIST,
            TrackTableModel.COL_ALBUM,
            TrackTableModel.COL_PLAYLISTS,
        ):
            if not self._table.isColumnHidden(col):
                w = self._table.columnWidth(col)
                if w >= 60:
                    col_widths[str(col)] = w
        if col_widths:
            self._settings.column_widths = col_widths
        save_settings(self._settings)

    # ------------------------------------------------------------------
    # Design Tokens, Live HiDPI Re-theming, and Live UK/EN i18n
    # ------------------------------------------------------------------

    def _retranslate_ui(self) -> None:
        self._demo_banner_lbl.setText(tr("demo_banner"))
        self._connect_real_btn.setText(tr("connect_ytm"))
        self._sort_btn.setText(tr("sort_btn"))
        self._refresh_pl_btn.setText(tr("refresh"))
        self._ru_filter_btn.setText(tr("ru_filter_btn"))
        self._tools_btn.setText(tr("tools_btn"))
        self._toggle_drawer_btn.setToolTip(tr("drawer_tip"))
        self._track_search.setPlaceholderText(tr("search_tracks"))

        self._filter_chips["all"].setText(tr("chip_all"))
        self._filter_chips["pending"].setText(tr("chip_pending"))
        self._filter_chips["failed"].setText(tr("chip_failed"))
        self._filter_chips["synced"].setText(tr("chip_synced"))

        self._open_ytm_btn.setText(tr("listen_btn"))
        self._move_btn.setText(tr("move_btn"))
        self._copy_btn.setText(tr("copy_btn"))
        self._undo_sel_btn.setText(tr("undo_changes_btn"))
        self._clear_sel_btn.setToolTip(tr("clear_selection_tip"))

        self._welcome_heading.setText(tr("welcome_title"))
        self._welcome_desc.setText(tr("welcome_desc"))
        self._welcome_connect_btn.setText(tr("connect_ytm"))
        self._welcome_demo_btn.setText(tr("open_demo"))

        self._loading_title_lbl.setText(tr("loading_title"))
        self._loading_hint_lbl.setText(tr("loading_hint"))

        self._track_model.retranslate()
        self._sidebar.retranslate_ui()
        self._sync_panel.retranslate_ui()
        self._reload_active_playlist_view()

    def _apply_design_tokens(self, tokens: DesignTokens) -> None:
        self._tokens = tokens
        c = tokens.colors
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(build_stylesheet(tokens))
        else:
            self.setStyleSheet(build_stylesheet(tokens))

        self._header_layout.setContentsMargins(
            tokens.space_6, tokens.space_4, tokens.space_6, tokens.space_4
        )
        self._header_layout.setSpacing(tokens.space_2)

        self._toolbar_layout.setContentsMargins(
            tokens.space_6, tokens.space_3, tokens.space_6, tokens.space_3
        )
        self._toolbar_layout.setSpacing(tokens.space_2)

        self._selection_wrapper_layout.setContentsMargins(
            tokens.space_6, 0, tokens.space_6, tokens.space_3
        )
        self._selection_layout.setContentsMargins(
            tokens.space_4, tokens.space_2, tokens.space_3, tokens.space_2
        )
        self._selection_layout.setSpacing(tokens.space_2)

        # Crisp HiDPI icons
        ic_sm = tokens.icon_sm
        ic_md = tokens.icon_md
        self._sort_btn.setIcon(icon("sort", c.on_surface_variant, ic_sm))
        self._sort_btn.setIconSize(QSize(ic_sm, ic_sm))
        self._refresh_pl_btn.setIcon(icon("refresh", c.on_surface_variant, ic_sm))
        self._refresh_pl_btn.setIconSize(QSize(ic_sm, ic_sm))
        self._ru_filter_btn.setIcon(icon("shield", c.on_surface_variant, ic_sm))
        self._ru_filter_btn.setIconSize(QSize(ic_sm, ic_sm))
        self._tools_btn.setIcon(icon("sliders", c.on_surface_variant, ic_sm))
        self._tools_btn.setIconSize(QSize(ic_sm, ic_sm))
        self._toggle_drawer_btn.setIcon(icon("panel_right", c.on_surface_variant, ic_md))
        self._toggle_drawer_btn.setIconSize(QSize(ic_md, ic_md))

        self._open_ytm_btn.setIcon(icon("external_link", c.on_primary_container, ic_sm))
        self._open_ytm_btn.setIconSize(QSize(ic_sm, ic_sm))
        self._move_btn.setIcon(icon("move", c.on_primary_container, ic_sm))
        self._move_btn.setIconSize(QSize(ic_sm, ic_sm))
        self._copy_btn.setIcon(icon("copy", c.on_primary_container, ic_sm))
        self._copy_btn.setIconSize(QSize(ic_sm, ic_sm))
        self._delete_btn.setIcon(icon("trash", c.failed_fg, ic_sm))
        self._delete_btn.setIconSize(QSize(ic_sm, ic_sm))
        self._undo_sel_btn.setIcon(icon("undo", c.primary, ic_sm))
        self._undo_sel_btn.setIconSize(QSize(ic_sm, ic_sm))
        self._clear_sel_btn.setIcon(icon("close", c.on_primary_container, ic_sm))
        self._clear_sel_btn.setIconSize(QSize(ic_sm, ic_sm))

        # Default column widths tuned so Track Title gets maximum readable space
        self._table.verticalHeader().setDefaultSectionSize(tokens.row_height)
        self._table.setColumnWidth(TrackTableModel.COL_INDEX, tokens.px(64))
        self._table.setColumnWidth(TrackTableModel.COL_ARTIST, tokens.px(156))
        self._table.setColumnWidth(TrackTableModel.COL_ALBUM, tokens.px(130))
        self._table.setColumnWidth(TrackTableModel.COL_PLAYLISTS, tokens.px(156))
        self._table.setColumnWidth(TrackTableModel.COL_DURATION, tokens.px(68))
        self._table.setColumnWidth(TrackTableModel.COL_STATUS, tokens.px(132))

        self._track_model.set_tokens(tokens)
        self._membership_delegate.set_tokens(tokens)
        self._status_delegate.set_tokens(tokens)
        self._sidebar.apply_tokens(tokens)
        self._sync_panel.apply_tokens(tokens)
        if self._web_player is not None:
            self._web_player.apply_tokens(tokens)

    def _on_toggle_theme(self) -> None:
        new_theme = ThemeMode.DARK if self._settings.theme == ThemeMode.LIGHT else ThemeMode.LIGHT
        self._settings.theme = new_theme
        save_settings(self._settings)
        self._apply_design_tokens(get_tokens(new_theme, self._settings.ui_scale))

    def _on_toggle_language(self) -> None:
        new_lang = (
            LanguageMode.EN if self._settings.language == LanguageMode.UK else LanguageMode.UK
        )
        self._settings.language = new_lang
        set_language(new_lang)
        save_settings(self._settings)
        self._retranslate_ui()

    def _on_scale_changed(self, factor: float) -> None:
        self._settings.ui_scale = factor
        save_settings(self._settings)
        self._apply_design_tokens(get_tokens(self._settings.theme, factor))

    def _step_scale(self, direction: int) -> None:
        steps = [1.0, 1.15, 1.25, 1.5]
        try:
            idx = steps.index(self._settings.ui_scale)
        except ValueError:
            idx = 0
        next_idx = max(0, min(len(steps) - 1, idx + direction))
        if next_idx != idx:
            self._on_scale_changed(steps[next_idx])

    def _on_toggle_drawer(self, visible: bool) -> None:
        self._sync_panel.setVisible(visible)
        self._settings.show_sync_drawer = visible
        save_settings(self._settings)

    def _on_auto_sync_toggled(self, enabled: bool) -> None:
        self._settings.auto_sync = enabled
        save_settings(self._settings)

    # ------------------------------------------------------------------
    # Provider & Account Switching
    # ------------------------------------------------------------------

    def _open_auth_dialog(self) -> None:
        dlg = AuthDialog(
            tokens=self._tokens,
            default_auth_path=self._settings.default_auth_path,
            current_auth_path=self._settings.auth_file,
            web_profile_dir=self._settings.web_profile_dir,
            parent=self,
        )
        if dlg.exec() != AuthDialog.DialogCode.Accepted:
            return

        if dlg.use_demo_mode:
            self._activate_demo_mode()
        elif dlg.selected_auth_path is not None:
            self._connect_live_account(dlg.selected_auth_path)

    def _activate_demo_mode(self) -> None:
        self._settings.demo_mode = True
        save_settings(self._settings)
        self._rebind_storage_and_provider(DemoMusicProvider())
        self._demo_banner.setVisible(True)
        self._on_pull_all()

    def _connect_live_account(self, auth_path: Path) -> None:
        try:
            provider = YTMusicProvider(auth_path)
        except AuthError as exc:
            QMessageBox.critical(self, "Auth error", str(exc))
            return

        self._settings.demo_mode = False
        self._settings.auth_file = str(auth_path)
        save_settings(self._settings)
        self._rebind_storage_and_provider(provider)
        if self._web_player is not None:
            self._web_player.sync_cookies_from_auth(auth_path)
        self._demo_banner.setVisible(False)
        self._on_pull_all()

    def _rebind_storage_and_provider(self, provider: MusicProvider) -> None:
        self._repo.close()
        self._repo = PlaylistRepository(self._settings.db_path)
        self._playlist_service = PlaylistService(self._repo)
        self._sync_service = SyncService(self._repo, provider)
        self._active_playlist_id = None
        self._sidebar.set_provider_name(provider.provider_name)
        self._reload_ui_from_cache()

    # ------------------------------------------------------------------
    # Cache -> UI Refresh
    # ------------------------------------------------------------------

    def _update_center_surface_visibility(self, has_data: bool) -> None:
        show_loading = (not has_data) and self._busy
        show_empty = (not has_data) and (not self._busy)
        self._loading_card.setVisible(show_loading)
        self._empty_card.setVisible(show_empty)
        self._table.setVisible(has_data)
        self._toolbar_strip.setVisible(has_data)

    def _reload_ui_from_cache(self) -> None:
        playlists = self._playlist_service.list_playlists()
        has_data = len(playlists) > 0
        self._update_center_surface_visibility(has_data)

        if has_data:
            valid_ids = {p.playlist_id for p in playlists}
            if self._active_playlist_id not in valid_ids:
                self._active_playlist_id = playlists[0].playlist_id
        else:
            self._active_playlist_id = None

        self._sidebar.set_playlists(playlists, selected_id=self._active_playlist_id)
        self._reload_active_playlist_view()
        self._reload_sync_panel()

    def _reload_active_playlist_view(self) -> None:
        if not self._active_playlist_id:
            if self._busy:
                self._playlist_title_lbl.setText(tr("loading_playlists"))
                self._playlist_meta_lbl.setText(tr("fetching_server"))
            else:
                self._playlist_title_lbl.setText(tr("select_playlist"))
                self._playlist_meta_lbl.setText(tr("no_playlists_loaded"))
            self._track_model.set_tracks([])
            self._sort_btn.setEnabled(False)
            self._refresh_pl_btn.setEnabled(False)
            self._ru_filter_btn.setEnabled(False)
            self._tools_btn.setEnabled(False)
            self._update_selection_bar()
            return

        playlist = self._playlist_service.get_playlist(self._active_playlist_id)
        if playlist is None:
            return

        tracks = self._playlist_service.list_tracks(playlist.playlist_id)
        is_liked = playlist.playlist_id == "LM"
        memberships = (
            self._playlist_service.get_other_playlist_memberships(exclude_playlist_id="LM")
            if is_liked
            else {}
        )
        self._track_model.set_tracks(tracks, memberships=memberships)
        self._table.setColumnHidden(TrackTableModel.COL_PLAYLISTS, not is_liked)

        # Show Sync Status column on Liked too if there are pending unlike operations
        has_liked_deltas = is_liked and any(
            t.sync_state != TrackSyncState.SYNCED for t in tracks
        )
        self._table.setColumnHidden(TrackTableModel.COL_STATUS, is_liked and not has_liked_deltas)

        has_any_album = any(bool(t.album) for t in tracks)
        self._table.setColumnHidden(
            TrackTableModel.COL_ALBUM,
            len(tracks) > 0 and not has_any_album,
        )

        # Unavailable filter chip appears only when unavailable tracks exist
        unavailable_count = sum(1 for t in tracks if not t.is_available)
        self._filter_chips["unavailable"].setVisible(unavailable_count > 0)
        if unavailable_count > 0:
            self._filter_chips["unavailable"].setText(
                tr("chip_unavailable", count=unavailable_count)
            )
        elif self._filter_chips["unavailable"].isChecked():
            self._filter_chips["all"].setChecked(True)
            self._proxy_model.set_state_filter("all")

        # Toggle Liked-only membership filter chips vs sync-status chips
        self._filter_chips["unassigned"].setVisible(is_liked)
        self._filter_chips["assigned"].setVisible(is_liked)
        self._filter_chips["pending"].setVisible(not is_liked or has_liked_deltas)
        self._filter_chips["failed"].setVisible(not is_liked or playlist.failed_count > 0)
        self._filter_chips["synced"].setVisible(not is_liked)

        unassigned_count = 0
        if is_liked:
            unassigned_count = sum(1 for t in tracks if not memberships.get(t.video_id))
            assigned_count = len(tracks) - unassigned_count
            self._filter_chips["unassigned"].setText(tr("chip_unassigned", count=unassigned_count))
            self._filter_chips["assigned"].setText(tr("chip_assigned", count=assigned_count))
            if self._filter_chips["synced"].isChecked():
                self._filter_chips["all"].setChecked(True)
                self._proxy_model.set_state_filter("all")
        elif (
            self._filter_chips["unassigned"].isChecked()
            or self._filter_chips["assigned"].isChecked()
        ):
            self._filter_chips["all"].setChecked(True)
            self._proxy_model.set_state_filter("all")

        index_width = self._tokens.px(78 if len(tracks) >= 10000 else 64)
        self._table.setColumnWidth(TrackTableModel.COL_INDEX, index_width)

        self._playlist_title_lbl.setText(playlist.title)
        is_en = get_language().value == "en"
        meta_parts = [
            f"{len(tracks)} tracks cached" if is_en else f"{len(tracks)} треків у кеші"
        ]
        if is_liked:
            meta_parts.append(
                f"unassigned: {unassigned_count}" if is_en else f"без плейлиста: {unassigned_count}"
            )
        if unavailable_count > 0:
            meta_parts.append(
                f"unavailable: {unavailable_count}"
                if is_en
                else f"недоступних: {unavailable_count}"
            )
        if playlist.last_synced_at:
            synced_str = playlist.last_synced_at.astimezone().strftime("%H:%M:%S")
            meta_parts.append(f"updated {synced_str}" if is_en else f"оновлено {synced_str}")
        if playlist.pending_count:
            meta_parts.append(
                f"{playlist.pending_count} pending"
                if is_en
                else f"{playlist.pending_count} очікує синхронізації"
            )
        if playlist.failed_count:
            meta_parts.append(
                f"{playlist.failed_count} failed"
                if is_en
                else f"{playlist.failed_count} помилок"
            )
        self._playlist_meta_lbl.setText(" · ".join(meta_parts))

        self._sort_btn.setEnabled(not self._busy and len(tracks) > 1)
        self._refresh_pl_btn.setEnabled(not self._busy and self._sync_service is not None)
        self._ru_filter_btn.setEnabled(not self._busy and len(tracks) > 0)
        self._tools_btn.setEnabled(not self._busy)
        self._update_selection_bar()

    def _reload_sync_panel(self) -> None:
        ops = self._playlist_service.list_operations(limit=250)
        summary = self._playlist_service.get_sync_summary()
        self._sync_panel.update_data(ops, summary)

    # ------------------------------------------------------------------
    # Playlist & Table Interaction
    # ------------------------------------------------------------------

    def _on_playlist_selected(self, playlist_id: str) -> None:
        self._active_playlist_id = playlist_id
        self._settings.last_playlist_id = playlist_id
        save_settings(self._settings)
        self._clear_selection()
        self._reload_active_playlist_view()

        playlist = self._playlist_service.get_playlist(playlist_id)
        tracks = self._playlist_service.list_tracks(playlist_id)
        if playlist and not tracks and playlist.last_synced_at is None and self._sync_service:
            self._on_refresh_current_playlist()

    def _on_search_changed(self, text: str) -> None:
        self._proxy_model.set_search_query(text)

    def _on_filter_chip_clicked(self, key: str) -> None:
        self._proxy_model.set_state_filter(key)

    def _selected_row_ids(self) -> list[str]:
        sel = self._table.selectionModel()
        if sel is None:
            return []
        ids: list[str] = []
        for proxy_idx in sel.selectedRows():
            src_idx = self._proxy_model.mapToSource(proxy_idx)
            row_id = self._track_model.data(src_idx, ROW_ID_ROLE)
            if isinstance(row_id, str):
                ids.append(row_id)
        return ids

    def _on_selection_changed(self) -> None:
        self._update_selection_bar()

    def _update_selection_bar(self) -> None:
        row_ids = self._selected_row_ids()
        count = len(row_ids)
        self._selection_bar_wrapper.setVisible(count > 0)
        if count == 0:
            return

        playlist = (
            self._playlist_service.get_playlist(self._active_playlist_id)
            if self._active_playlist_id
            else None
        )
        editable = bool(playlist and playlist.is_editable)
        is_liked = bool(playlist and playlist.playlist_id == "LM")

        self._selection_lbl.setText(tr("selected_count", count=count))
        self._move_btn.setEnabled(editable and not self._busy)
        self._delete_btn.setEnabled((editable or is_liked) and not self._busy)
        self._delete_btn.setText(tr("unlike_btn") if is_liked else tr("delete"))
        self._copy_btn.setEnabled(not self._busy)

        has_local = False
        for rid in row_ids:
            tr_obj = self._repo.get_track(rid)
            if tr_obj and tr_obj.sync_state in (
                TrackSyncState.PENDING_ADD,
                TrackSyncState.PENDING_REMOVE,
                TrackSyncState.FAILED,
            ):
                has_local = True
                break
        self._undo_sel_btn.setVisible(has_local)

    def _clear_selection(self) -> None:
        if self._table.selectionModel():
            self._table.selectionModel().clearSelection()
        self._selection_bar_wrapper.setVisible(False)

    def _on_table_context_menu(self, pos: QPoint) -> None:
        idx = self._table.indexAt(pos)
        if not idx.isValid():
            return
        if not self._table.selectionModel().isRowSelected(idx.row(), idx.parent()):
            self._table.selectionModel().select(
                idx,
                QItemSelectionModel.SelectionFlag.ClearAndSelect
                | QItemSelectionModel.SelectionFlag.Rows,
            )

        row_ids = self._selected_row_ids()
        if not row_ids or not self._active_playlist_id:
            return

        playlist = self._playlist_service.get_playlist(self._active_playlist_id)
        editable = bool(playlist and playlist.is_editable)
        is_liked = bool(playlist and playlist.playlist_id == "LM")
        is_en = get_language().value == "en"

        menu = QMenu(self)

        first_track = self._repo.get_track(row_ids[0])
        if first_track is not None:
            play_lbl = (
                f"Play «{first_track.title}» in player window"
                if is_en
                else f"Слухати «{first_track.title}» у вікні плеєра"
            )
            act_play = QAction(play_lbl, self)
            act_play.triggered.connect(
                lambda _=False, t=first_track: self._open_track_in_player(t)
            )
            menu.addAction(act_play)

            ext_lbl = "Open in external browser" if is_en else "Відкрити в зовнішньому браузері"
            act_open = QAction(ext_lbl, self)
            act_open.triggered.connect(
                lambda _=False, t=first_track: self._open_track_in_external_browser(t)
            )
            menu.addAction(act_open)

            primary_artist = first_track.artists.split(",")[0].strip()
            if primary_artist:
                sel_artist_lbl = (
                    f"Select all tracks by «{primary_artist}»"
                    if is_en
                    else f"Виділити всі треки «{primary_artist}»"
                )
                act_sel_artist = QAction(sel_artist_lbl, self)
                act_sel_artist.triggered.connect(
                    lambda _=False, a=primary_artist: self._select_tracks_by_artist(a)
                )
                menu.addAction(act_sel_artist)
            menu.addSeparator()

        move_lbl = (
            f"Move to playlist ({len(row_ids)})…"
            if is_en
            else f"Перемістити в інший плейлист ({len(row_ids)})…"
        )
        act_move = QAction(move_lbl, self)
        act_move.setEnabled(editable and not self._busy)
        act_move.triggered.connect(lambda: self._on_transfer_selected("move"))
        menu.addAction(act_move)

        copy_lbl = (
            f"Copy to playlist ({len(row_ids)})…"
            if is_en
            else f"Копіювати в плейлист ({len(row_ids)})…"
        )
        act_copy = QAction(copy_lbl, self)
        act_copy.setEnabled(not self._busy)
        act_copy.triggered.connect(lambda: self._on_transfer_selected("copy"))
        menu.addAction(act_copy)

        menu.addSeparator()

        if is_liked:
            del_lbl = (
                f"Unlike ({len(row_ids)})"
                if is_en
                else f"Зняти лайк ({len(row_ids)})"
            )
        else:
            del_lbl = (
                f"Remove from playlist ({len(row_ids)})"
                if is_en
                else f"Видалити з плейлиста ({len(row_ids)})"
            )
        act_del = QAction(del_lbl, self)
        act_del.setEnabled((editable or is_liked) and not self._busy)
        act_del.triggered.connect(self._on_delete_selected)
        menu.addAction(act_del)

        act_undo = QAction(tr("undo_changes_btn"), self)
        act_undo.setEnabled(not self._busy)
        act_undo.triggered.connect(self._on_discard_selected)
        menu.addAction(act_undo)

        menu.exec(self._table.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------
    # Tools, Artists, Unavailable, Global Search & Export
    # ------------------------------------------------------------------

    def _on_open_tools_menu(self) -> None:
        if not self._active_playlist_id:
            return
        playlist = self._playlist_service.get_playlist(self._active_playlist_id)
        if playlist is None:
            return

        menu = QMenu(self)

        act_dupes = QAction(tr("dupes_btn") + "…", self)
        act_dupes.setEnabled(playlist.is_editable and not self._busy)
        act_dupes.triggered.connect(self._on_find_duplicates)
        menu.addAction(act_dupes)

        act_unavail = QAction(tr("unavailable_menu"), self)
        act_unavail.setEnabled(not self._busy)
        act_unavail.triggered.connect(self._on_find_unavailable)
        menu.addAction(act_unavail)

        act_artists = QAction(tr("artists_menu"), self)
        act_artists.triggered.connect(self._on_open_artists_dialog)
        menu.addAction(act_artists)

        act_search = QAction(tr("global_search") + " (Ctrl+Shift+F)…", self)
        act_search.triggered.connect(self._on_open_global_search)
        menu.addAction(act_search)

        menu.addSeparator()

        act_exp_pl = QAction(tr("export_pl_menu"), self)
        act_exp_pl.triggered.connect(lambda: self._on_export_playlist(playlist.playlist_id))
        menu.addAction(act_exp_pl)

        act_exp_all = QAction(tr("export_all_menu"), self)
        act_exp_all.triggered.connect(self._on_export_library)
        menu.addAction(act_exp_all)

        if playlist.is_editable and self._sync_service is not None:
            menu.addSeparator()
            act_edit = QAction(tr("edit_pl_menu"), self)
            act_edit.setEnabled(not self._busy)
            act_edit.triggered.connect(lambda: self._on_edit_playlist(playlist.playlist_id))
            menu.addAction(act_edit)

            act_delete = QAction(tr("delete_pl_menu"), self)
            act_delete.setEnabled(not self._busy)
            act_delete.triggered.connect(lambda: self._on_delete_playlist(playlist.playlist_id))
            menu.addAction(act_delete)

        pos = self._tools_btn.mapToGlobal(QPoint(0, self._tools_btn.height()))
        menu.exec(pos)

    def _on_open_global_search(self) -> None:
        dlg = GlobalSearchDialog(self._tokens, self._playlist_service, parent=self)
        if dlg.exec() != GlobalSearchDialog.DialogCode.Accepted:
            return

        if dlg.jump_target is not None:
            pid, row_id = dlg.jump_target
            if pid != self._active_playlist_id:
                self._sidebar.select_playlist(pid)
                self._on_playlist_selected(pid)
            self._filter_chips["all"].setChecked(True)
            self._proxy_model.set_state_filter("all")
            self._track_search.clear()
            self._select_rows_by_id({row_id})
        elif dlg.remove_targets:
            grouped: dict[str, list[str]] = {}
            for pid, rid in dlg.remove_targets:
                grouped.setdefault(pid, []).append(rid)
            total_ops = 0
            for pid, rids in grouped.items():
                ops = self._playlist_service.stage_remove_tracks(pid, rids)
                total_ops += len(ops)
            self._reload_ui_from_cache()
            is_en = get_language().value == "en"
            self._status_bar.showMessage(
                f"Staged removals across playlists: {total_ops}"
                if is_en
                else f"Додано в чергу видалення з усіх плейлистів: {total_ops}",
                5000,
            )
            self._maybe_auto_sync()

    def _on_open_artists_dialog(self) -> None:
        if not self._active_playlist_id:
            return
        playlist = self._playlist_service.get_playlist(self._active_playlist_id)
        if playlist is None:
            return
        ranked = self._playlist_service.get_top_artists(self._active_playlist_id)
        if not ranked:
            return
        dlg = ArtistsDialog(self._tokens, playlist.title, ranked, parent=self)
        if dlg.exec() == ArtistsDialog.DialogCode.Accepted and dlg.selected_artist:
            self._select_tracks_by_artist(dlg.selected_artist)

    def _select_tracks_by_artist(self, artist_name: str) -> None:
        if not self._active_playlist_id:
            return
        tracks = self._playlist_service.list_tracks(self._active_playlist_id)
        matched = {
            t.row_id
            for t in tracks
            if self._playlist_service.track_matches_artist(t, artist_name)
        }
        if matched:
            self._select_rows_by_id(matched)
            is_en = get_language().value == "en"
            self._status_bar.showMessage(
                f"Selected {len(matched)} tracks by «{artist_name}»"
                if is_en
                else f"Виділено треків «{artist_name}»: {len(matched)}",
                4000,
            )

    def _on_find_unavailable(self) -> None:
        if not self._active_playlist_id or self._busy:
            return
        playlist = self._playlist_service.get_playlist(self._active_playlist_id)
        if playlist is None:
            return
        unavailable = self._playlist_service.find_unavailable_tracks(self._active_playlist_id)
        is_en = get_language().value == "en"
        if not unavailable:
            QMessageBox.information(
                self,
                "All tracks available" if is_en else "Усі треки доступні",
                (
                    f"No unavailable tracks found in «{playlist.title}»."
                    if is_en
                    else f"У плейлисті «{playlist.title}» немає недоступних треків."
                ),
            )
            return

        dlg = UnavailableTracksDialog(
            self._tokens,
            playlist.title,
            unavailable,
            is_liked=(playlist.playlist_id == "LM"),
            parent=self,
        )
        if dlg.exec() != UnavailableTracksDialog.DialogCode.Accepted or not dlg.selected_row_ids:
            return

        ops = self._playlist_service.stage_remove_tracks(
            self._active_playlist_id,
            dlg.selected_row_ids,
        )
        self._reload_ui_from_cache()
        self._status_bar.showMessage(
            f"Staged unavailable track removals: {len(ops)}"
            if is_en
            else f"Додано в чергу очищення недоступних треків: {len(ops)}",
            5000,
        )
        self._maybe_auto_sync()

    def _on_export_playlist(self, playlist_id: str) -> None:
        playlist = self._playlist_service.get_playlist(playlist_id)
        if playlist is None:
            return
        tracks = self._playlist_service.list_tracks(playlist_id)
        safe_name = "".join(
            ch if ch.isalnum() or ch in (" ", "-", "_") else "_" for ch in playlist.title
        ).strip() or "playlist"

        is_en = get_language().value == "en"
        path_str, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Export Playlist" if is_en else "Експортувати плейлист",
            str(Path.home() / f"{safe_name}.csv"),
            "CSV (*.csv);;JSON (*.json)",
        )
        if not path_str:
            return

        out_path = Path(path_str)
        if "JSON" in selected_filter or out_path.suffix.lower() == ".json":
            if out_path.suffix.lower() != ".json":
                out_path = out_path.with_suffix(".json")
            count = export_playlist_json(playlist, tracks, out_path)
        else:
            if out_path.suffix.lower() != ".csv":
                out_path = out_path.with_suffix(".csv")
            count = export_playlist_csv(playlist, tracks, out_path)

        self._status_bar.showMessage(
            f"Exported {count} tracks to {out_path.name}"
            if is_en
            else f"Експортовано {count} тр. у {out_path.name}",
            6000,
        )

    def _on_export_library(self) -> None:
        playlists = self._playlist_service.list_playlists()
        if not playlists:
            return
        is_en = get_language().value == "en"
        path_str, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Backup Full Library" if is_en else "Бекап усієї бібліотеки",
            str(Path.home() / "ytm_library_backup.json"),
            "JSON (*.json);;CSV (*.csv)",
        )
        if not path_str:
            return

        bundle = [(pl, self._playlist_service.list_tracks(pl.playlist_id)) for pl in playlists]
        out_path = Path(path_str)
        if "CSV" in selected_filter or out_path.suffix.lower() == ".csv":
            if out_path.suffix.lower() != ".csv":
                out_path = out_path.with_suffix(".csv")
            count = export_library_csv(bundle, out_path)
        else:
            if out_path.suffix.lower() != ".json":
                out_path = out_path.with_suffix(".json")
            count = export_library_json(bundle, out_path)

        self._status_bar.showMessage(
            f"Backed up {len(playlists)} playlists ({count} tracks) to {out_path.name}"
            if is_en
            else f"Збережено бекап: {len(playlists)} плейлистів ({count} тр.) у {out_path.name}",
            6000,
        )

    def _on_edit_playlist(self, playlist_id: str) -> None:
        if self._sync_service is None or self._busy:
            return
        playlist = self._playlist_service.get_playlist(playlist_id)
        if playlist is None or not playlist.is_editable:
            return
        dlg = EditPlaylistDialog(self._tokens, playlist, parent=self)
        if dlg.exec() != EditPlaylistDialog.DialogCode.Accepted:
            return

        self._run_background(
            self._sync_service.edit_playlist_metadata,
            lambda updated: (
                self._reload_ui_from_cache(),
                self._status_bar.showMessage(f"Оновлено плейлист «{updated.title}»", 5000),
            ),
            f"Оновлення «{dlg.playlist_title}» на сервері…",
            playlist_id,
            dlg.playlist_title,
            dlg.playlist_description,
            dlg.playlist_privacy,
        )

    def _on_delete_playlist(self, playlist_id: str) -> None:
        if self._sync_service is None or self._busy:
            return
        playlist = self._playlist_service.get_playlist(playlist_id)
        if playlist is None or not playlist.is_editable:
            return

        is_en = get_language().value == "en"
        answer = QMessageBox.question(
            self,
            "Delete playlist?" if is_en else "Видалити плейлист?",
            (
                f"Permanently delete playlist «{playlist.title}» ({playlist.track_count} tracks) "
                "on YouTube Music?"
                if is_en
                else f"Назавжди видалити плейлист «{playlist.title}» ({playlist.track_count} тр.) "
                "на YouTube Music?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._run_background(
            self._sync_service.delete_playlist,
            lambda deleted_title: (
                self._reload_ui_from_cache(),
                self._status_bar.showMessage(
                    f"Deleted playlist «{deleted_title}»"
                    if is_en
                    else f"Плейлист «{deleted_title}» видалено на сервері",
                    5000,
                ),
            ),
            f"Видалення плейлиста «{playlist.title}»…",
            playlist_id,
        )

    # ------------------------------------------------------------------
    # Local Staging Mutations
    # ------------------------------------------------------------------

    def _on_delete_selected(self) -> None:
        if not self._active_playlist_id or self._busy:
            return
        row_ids = self._selected_row_ids()
        if not row_ids:
            return
        try:
            ops = self._playlist_service.stage_remove_tracks(self._active_playlist_id, row_ids)
        except YtmManagerError as exc:
            QMessageBox.warning(self, "Action unavailable", str(exc))
            return

        self._clear_selection()
        self._reload_ui_from_cache()
        is_liked = self._active_playlist_id == "LM"
        is_en = get_language().value == "en"
        if is_liked:
            msg = (
                f"Staged {len(ops)} unlikes. Click Sync to apply on server."
                if is_en
                else f"Додано в чергу зняття лайків: {len(ops)} тр."
            )
        else:
            msg = (
                f"Staged {len(ops)} removals. Click Sync to apply on server."
                if is_en
                else f"Додано в чергу видалення: {len(ops)} тр."
            )
        self._status_bar.showMessage(msg, 5000)
        self._maybe_auto_sync()

    def _on_transfer_selected(self, mode: str) -> None:
        if not self._active_playlist_id or self._busy:
            return
        row_ids = self._selected_row_ids()
        if not row_ids:
            return

        source_pid = self._active_playlist_id
        playlists = self._playlist_service.list_playlists()
        dlg = TransferTracksDialog(
            tokens=self._tokens,
            playlists=playlists,
            source_playlist_id=source_pid,
            track_count=len(row_ids),
            mode=mode,
            duplicate_counter=lambda target_pid: self._playlist_service.count_existing_in_target(
                source_pid, target_pid, row_ids
            ),
            parent=self,
        )
        if dlg.exec() != TransferTracksDialog.DialogCode.Accepted or not dlg.selected_playlist_id:
            return

        skip_dupes = dlg.skip_duplicates
        is_en = get_language().value == "en"
        try:
            if mode == "move":
                ops = self._playlist_service.stage_move_tracks(
                    source_pid,
                    dlg.selected_playlist_id,
                    row_ids,
                    skip_duplicates=skip_dupes,
                )
                msg = (
                    f"Staged {len(ops)} move operations"
                    if is_en
                    else f"Заплановано переміщення ({len(ops)} операцій)"
                )
            else:
                ops = self._playlist_service.stage_copy_tracks(
                    source_pid,
                    dlg.selected_playlist_id,
                    row_ids,
                    skip_duplicates=skip_dupes,
                )
                skipped = len(row_ids) - len(ops)
                if skipped > 0:
                    msg = (
                        f"Staged {len(ops)} copies (skipped {skipped} duplicates)"
                        if is_en
                        else f"Заплановано копіювання: {len(ops)} тр. (пропущено дублів: {skipped})"
                    )
                else:
                    msg = (
                        f"Staged {len(ops)} track copies"
                        if is_en
                        else f"Заплановано копіювання: {len(ops)} тр."
                    )
        except YtmManagerError as exc:
            QMessageBox.warning(self, "Action unavailable", str(exc))
            return

        self._clear_selection()
        self._reload_ui_from_cache()
        self._status_bar.showMessage(msg, 5000)
        self._maybe_auto_sync()

    def _on_find_duplicates(self) -> None:
        if not self._active_playlist_id or self._busy:
            return
        playlist = self._playlist_service.get_playlist(self._active_playlist_id)
        if playlist is None:
            return

        duplicates = self._playlist_service.find_duplicates(self._active_playlist_id)
        is_en = get_language().value == "en"
        if not duplicates:
            QMessageBox.information(
                self,
                "No duplicates found" if is_en else "Дублікатів не знайдено",
                (
                    f"All tracks in «{playlist.title}» are unique."
                    if is_en
                    else f"У плейлисті «{playlist.title}» усі треки унікальні."
                ),
            )
            return

        dlg = DuplicatesDialog(self._tokens, playlist.title, duplicates, parent=self)
        if dlg.exec() != DuplicatesDialog.DialogCode.Accepted or not dlg.selected_row_ids:
            return

        ops = self._playlist_service.stage_remove_tracks(
            self._active_playlist_id,
            dlg.selected_row_ids,
        )
        self._reload_ui_from_cache()
        self._status_bar.showMessage(f"Додано в чергу видалення дублікатів: {len(ops)} тр.", 5000)
        self._maybe_auto_sync()

    def _on_open_ru_filter(self) -> None:
        if not self._active_playlist_id or self._busy:
            return
        playlist = self._playlist_service.get_playlist(self._active_playlist_id)
        if playlist is None:
            return

        tracks = self._playlist_service.list_tracks(self._active_playlist_id)
        rules = load_ru_rules(self._settings.ru_rules_path)
        is_liked = playlist.playlist_id == "LM"
        dlg = RuFilterDialog(
            tokens=self._tokens,
            playlist_title=playlist.title,
            tracks=tracks,
            rules=rules,
            rules_path=self._settings.ru_rules_path,
            is_editable=playlist.is_editable,
            is_liked=is_liked,
            parent=self,
        )
        if dlg.exec() != RuFilterDialog.DialogCode.Accepted or not dlg.selected_row_ids:
            return

        if playlist.is_editable or is_liked:
            ops = self._playlist_service.stage_remove_tracks(
                self._active_playlist_id,
                dlg.selected_row_ids,
            )
            self._reload_ui_from_cache()
            self._status_bar.showMessage(
                f"Додано в чергу (Фільтр RU): {len(ops)} тр.",
                6000,
            )
            self._maybe_auto_sync()
        else:
            self._select_rows_by_id(set(dlg.selected_row_ids))
            self._status_bar.showMessage(
                f"Виділено треків у таблиці: {len(dlg.selected_row_ids)}",
                5000,
            )

    def _select_rows_by_id(self, row_ids: set[str]) -> None:
        sel = self._table.selectionModel()
        if sel is None:
            return
        sel.clearSelection()
        first_idx = None
        for proxy_row in range(self._proxy_model.rowCount()):
            p_idx = self._proxy_model.index(proxy_row, 0)
            src_idx = self._proxy_model.mapToSource(p_idx)
            rid = self._track_model.data(src_idx, ROW_ID_ROLE)
            if rid in row_ids:
                sel.select(
                    p_idx,
                    QItemSelectionModel.SelectionFlag.Select
                    | QItemSelectionModel.SelectionFlag.Rows,
                )
                if first_idx is None:
                    first_idx = p_idx
        if first_idx is not None:
            self._table.scrollTo(first_idx)
        self._update_selection_bar()

    # ------------------------------------------------------------------
    # Official YouTube Music Web Player (Single Reusable Window)
    # ------------------------------------------------------------------

    def _on_table_double_clicked(self, proxy_index: Any) -> None:
        if not proxy_index.isValid():
            return
        src_idx = self._proxy_model.mapToSource(proxy_index)
        track = self._track_model.data(src_idx, TRACK_ROLE)
        if isinstance(track, PlaylistTrack):
            self._open_track_in_player(track)

    def _on_open_selected_in_browser(self) -> None:
        row_ids = self._selected_row_ids()
        if not row_ids:
            return
        track = self._repo.get_track(row_ids[0])
        if track is not None:
            self._open_track_in_player(track)

    def _ensure_web_player(self) -> Any:
        if self._web_player is None:
            from ytm_manager.ui.widgets.web_player_window import YouTubeMusicWebWindow

            auth_path = None if self._settings.demo_mode else self._settings.resolved_auth_path
            self._web_player = YouTubeMusicWebWindow(
                tokens=self._tokens,
                profile_dir=self._settings.web_profile_dir,
                auth_path=auth_path,
                parent=None,
            )
        return self._web_player

    def _open_track_in_player(self, track: PlaylistTrack) -> None:
        if track.video_id.startswith("vid_"):
            self._status_bar.showMessage(
                "У Demo-режимі використовуються тестові треки без посилань на YouTube Music.",
                5000,
            )
            return
        url = build_youtube_music_url(track.video_id, track.playlist_id)
        player = self._ensure_web_player()
        player.open_track(track, url)
        self._status_bar.showMessage(f"Відкрито у вікні плеєра: {track.title}", 4000)

    def _open_track_in_external_browser(self, track: PlaylistTrack) -> None:
        if track.video_id.startswith("vid_"):
            self._status_bar.showMessage(
                "У Demo-режимі використовуються тестові треки без посилань на YouTube Music.",
                5000,
            )
            return
        url = build_youtube_music_url(track.video_id, track.playlist_id)
        QDesktopServices.openUrl(QUrl(url))
        self._status_bar.showMessage(f"Відкрито в зовнішньому браузері: {track.title}", 4000)

    def _on_discard_selected(self) -> None:
        if self._busy:
            return
        row_ids = self._selected_row_ids()
        if not row_ids:
            return
        reverted = self._playlist_service.discard_operations_for_rows(row_ids)
        if reverted:
            self._reload_ui_from_cache()
            self._status_bar.showMessage(f"Скасовано локальних змін: {reverted}", 4000)

    def _on_discard_single_op(self, op_id: str) -> None:
        if self._busy:
            return
        if self._playlist_service.discard_operation(op_id):
            self._reload_ui_from_cache()
            self._status_bar.showMessage("Локальну зміну скасовано", 3000)

    def _on_discard_all_pending(self) -> None:
        if self._busy:
            return
        count = self._playlist_service.discard_all_pending()
        if count:
            self._reload_ui_from_cache()
            self._status_bar.showMessage(f"Чергу очищено (скасовано змін: {count})", 4000)

    def _on_retry_single_op(self, op_id: str) -> None:
        if self._busy:
            return
        if self._playlist_service.retry_failed_operations([op_id]):
            self._reload_ui_from_cache()
            self._on_push_pending()

    def _on_retry_all_failed(self) -> None:
        if self._busy:
            return
        if self._playlist_service.retry_failed_operations():
            self._reload_ui_from_cache()
            self._on_push_pending()

    def _on_clear_history(self) -> None:
        removed = self._playlist_service.clear_accepted_history()
        self._reload_sync_panel()
        self._status_bar.showMessage(f"Очищено записів журналу: {removed}", 3000)

    def _maybe_auto_sync(self) -> None:
        if self._settings.auto_sync and self._sync_service is not None and not self._busy:
            self._on_push_pending()

    # ------------------------------------------------------------------
    # Async Server Sync Actions (Main-Thread-Safe BackgroundTaskManager)
    # ------------------------------------------------------------------

    def _run_background(
        self,
        fn: Callable[..., Any],
        on_done: Callable[[Any], None],
        status_message: str,
        *args: Any,
        pass_progress: bool = False,
        **kwargs: Any,
    ) -> None:
        if self._busy:
            return
        self._set_busy(True, status_message)
        self._tasks.submit(
            fn,
            args=args,
            kwargs=kwargs,
            pass_progress=pass_progress,
            on_progress=self._on_worker_progress,
            on_finished=lambda result: self._on_worker_done(result, on_done),
            on_error=self._on_worker_error,
            on_session_expired=self._on_session_expired,
        )

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        self._sidebar.set_busy(busy)
        self._sync_panel.set_busy(busy)
        self._sort_btn.setEnabled(not busy and self._active_playlist_id is not None)
        self._refresh_pl_btn.setEnabled(not busy and self._sync_service is not None)
        self._tools_btn.setEnabled(not busy and self._active_playlist_id is not None)
        self._progress_bar.setVisible(busy)
        has_data = len(self._playlist_service.list_playlists()) > 0
        self._update_center_surface_visibility(has_data)
        if busy:
            self._progress_bar.setRange(0, 0)
            self._loading_progress_bar.setRange(0, 0)
            if message:
                self._status_bar.showMessage(message)
                self._loading_step_lbl.setText(message)
            if not has_data:
                self._playlist_title_lbl.setText(tr("loading_playlists"))
                self._playlist_meta_lbl.setText(tr("fetching_server"))
        self._update_selection_bar()

    def _on_worker_progress(self, current: int, total: int, message: str) -> None:
        if current > 0 and total > 0:
            self._progress_bar.setRange(0, total)
            self._progress_bar.setValue(current)
            self._loading_progress_bar.setRange(0, total)
            self._loading_progress_bar.setValue(current)
        else:
            self._progress_bar.setRange(0, 0)
            self._loading_progress_bar.setRange(0, 0)
        self._status_bar.showMessage(message)
        self._loading_step_lbl.setText(message)
        self._reload_sync_panel()

    def _on_worker_done(self, result: Any, callback: Callable[[Any], None]) -> None:
        self._set_busy(False)
        callback(result)

    def _on_worker_error(self, error_msg: str) -> None:
        self._set_busy(False)
        self._reload_ui_from_cache()
        self._status_bar.showMessage("Operation error", 5000)
        QMessageBox.critical(self, "Sync error", error_msg)

    def _on_session_expired(self, detail_msg: str) -> None:
        self._set_busy(False)
        self._reload_ui_from_cache()
        self._status_bar.showMessage(tr("session_expired_title"), 8000)
        answer = QMessageBox.warning(
            self,
            tr("session_expired_title"),
            f"{tr('session_expired_body')}\n\n{detail_msg}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._open_auth_dialog()

    def _on_pull_all(self) -> None:
        if self._sync_service is None:
            self._open_auth_dialog()
            return
        self._run_background(
            self._sync_service.pull_all,
            self._after_pull_all,
            tr("loading_playlists"),
            pass_progress=True,
        )

    def _after_pull_all(self, playlists: list[Playlist]) -> None:
        self._reload_ui_from_cache()
        self._status_bar.showMessage(f"Loaded playlists: {len(playlists)}", 5000)

    def _on_open_sort_menu(self) -> None:
        if not self._active_playlist_id:
            return
        playlist = self._playlist_service.get_playlist(self._active_playlist_id)
        if playlist is None:
            return

        is_en = get_language().value == "en"
        menu = QMenu(self)

        local_hdr = menu.addAction(
            "Local view (no server changes)"
            if is_en
            else "Локальний перегляд (без змін на сервері)"
        )
        local_hdr.setEnabled(False)

        act_pos_asc = QAction(
            "Playlist order (1 → N)" if is_en else "Порядок у плейлисті (1 → N)", self
        )
        act_pos_asc.triggered.connect(
            lambda: self._table.sortByColumn(TrackTableModel.COL_INDEX, Qt.SortOrder.AscendingOrder)
        )
        menu.addAction(act_pos_asc)

        act_pos_desc = QAction(
            "Reverse order (N → 1)" if is_en else "Зворотний порядок (N → 1)", self
        )
        act_pos_desc.triggered.connect(
            lambda: self._table.sortByColumn(
                TrackTableModel.COL_INDEX, Qt.SortOrder.DescendingOrder
            )
        )
        menu.addAction(act_pos_desc)

        act_title = QAction("Title (A → Z)" if is_en else "Назва (А → Я)", self)
        act_title.triggered.connect(
            lambda: self._table.sortByColumn(TrackTableModel.COL_TITLE, Qt.SortOrder.AscendingOrder)
        )
        menu.addAction(act_title)

        act_artist = QAction("Artist (A → Z)" if is_en else "Виконавець (А → Я)", self)
        act_artist.triggered.connect(
            lambda: self._table.sortByColumn(
                TrackTableModel.COL_ARTIST, Qt.SortOrder.AscendingOrder
            )
        )
        menu.addAction(act_artist)

        menu.addSeparator()

        can_server_sort = bool(playlist.is_editable and self._sync_service is not None)
        if is_en:
            srv_lbl = (
                "YouTube Music server sort"
                if can_server_sort
                else "Server sort (unavailable for Liked Songs)"
            )
            server_options: tuple[tuple[str, PlaylistSortMode], ...] = (
                ("Date added: newest first", PlaylistSortMode.NEWEST_FIRST),
                ("Date added: oldest first", PlaylistSortMode.NEWEST_LAST),
                ("Title (on server)", PlaylistSortMode.TITLE),
                ("Artist (on server)", PlaylistSortMode.ARTIST),
                ("Manual order (on server)", PlaylistSortMode.MANUAL),
            )
        else:
            srv_lbl = (
                "Сортування на сервері YouTube Music"
                if can_server_sort
                else "Серверне сортування (недоступно для «Сподобалося»)"
            )
            server_options = (
                ("За датою додавання: спочатку новіші", PlaylistSortMode.NEWEST_FIRST),
                ("За датою додавання: спочатку старіші", PlaylistSortMode.NEWEST_LAST),
                ("За назвою (на сервері)", PlaylistSortMode.TITLE),
                ("За виконавцем (на сервері)", PlaylistSortMode.ARTIST),
                ("Ручний порядок (на сервері)", PlaylistSortMode.MANUAL),
            )

        srv_hdr = menu.addAction(srv_lbl)
        srv_hdr.setEnabled(False)

        for label, mode in server_options:
            act = QAction(label, self)
            act.setEnabled(can_server_sort and not self._busy)
            act.triggered.connect(lambda _=False, m=mode: self._on_server_sort(m))
            menu.addAction(act)

        pos = self._sort_btn.mapToGlobal(QPoint(0, self._sort_btn.height()))
        menu.exec(pos)

    def _on_server_sort(self, sort_mode: PlaylistSortMode) -> None:
        if self._sync_service is None or not self._active_playlist_id or self._busy:
            return
        pid = self._active_playlist_id
        self._run_background(
            self._sync_service.sort_playlist_on_server,
            self._after_server_sort,
            "Applying server sort order…",
            pid,
            sort_mode,
        )

    def _after_server_sort(self, tracks: list[Any]) -> None:
        self._table.sortByColumn(TrackTableModel.COL_INDEX, Qt.SortOrder.AscendingOrder)
        self._reload_ui_from_cache()
        self._status_bar.showMessage(f"Server applied new order ({len(tracks)} tracks)", 5000)

    def _on_refresh_current_playlist(self) -> None:
        if self._sync_service is None or not self._active_playlist_id:
            return
        pid = self._active_playlist_id
        self._run_background(
            self._sync_service.pull_playlist,
            lambda tracks: (
                self._reload_ui_from_cache(),
                self._status_bar.showMessage(f"Refreshed ({len(tracks)} tracks)", 4000),
            ),
            "Refreshing playlist…",
            pid,
        )

    def _on_create_playlist(self) -> None:
        if self._sync_service is None:
            self._open_auth_dialog()
            return
        dlg = NewPlaylistDialog(self._tokens, parent=self)
        if dlg.exec() != NewPlaylistDialog.DialogCode.Accepted:
            return

        self._run_background(
            self._sync_service.create_playlist,
            self._after_playlist_created,
            f"Creating «{dlg.playlist_title}»…",
            dlg.playlist_title,
            dlg.playlist_description,
            dlg.playlist_privacy,
        )

    def _after_playlist_created(self, created: Playlist) -> None:
        self._active_playlist_id = created.playlist_id
        self._reload_ui_from_cache()
        self._status_bar.showMessage(f"Created «{created.title}» on server", 5000)

    def _on_push_pending(self) -> None:
        if self._sync_service is None:
            self._open_auth_dialog()
            return
        summary = self._playlist_service.get_sync_summary()
        if summary.pending == 0:
            self._status_bar.showMessage(tr("all_synced_btn"), 3000)
            return

        self._run_background(
            self._sync_service.push_pending,
            self._after_push_pending,
            f"Pushing {summary.pending} changes…",
            pass_progress=True,
        )

    def _after_push_pending(self, report: PushReport) -> None:
        self._reload_ui_from_cache()
        if report.session_expired:
            self._on_session_expired("HTTP 401/403 during sync push.")
            return
        if report.failed == 0:
            self._status_bar.showMessage(
                f"Server confirmed all changes: {report.accepted}/{report.total}",
                6000,
            )
        else:
            self._status_bar.showMessage(
                f"Accepted: {report.accepted}, failed: {report.failed}. Check Sync Activity.",
                8000,
            )

    def closeEvent(self, event: Any) -> None:
        self._persist_window_state()
        if self._web_player is not None:
            self._web_player.shutdown()
            self._web_player = None
        self._repo.close()
        super().closeEvent(event)
