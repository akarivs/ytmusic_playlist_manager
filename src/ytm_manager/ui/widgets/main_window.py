"""Main three-pane Material Design 3 application window."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QItemSelectionModel, QObject, QPoint, QSize, Qt, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.config.settings import AppSettings, LanguageMode, ThemeMode, save_settings
from ytm_manager.domain.exceptions import AuthError, YtmManagerError
from ytm_manager.domain.models import (
    CatalogTrack,
    Playlist,
    PlaylistSortMode,
    PlaylistTrack,
    TrackSyncState,
)
from ytm_manager.domain.ru_filter import load_ru_rules
from ytm_manager.i18n import set_language, tr
from ytm_manager.infrastructure.storage.repository import PlaylistRepository
from ytm_manager.infrastructure.youtube.client import YTMusicProvider
from ytm_manager.infrastructure.youtube.demo_provider import DemoMusicProvider
from ytm_manager.infrastructure.youtube.protocol import MusicProvider
from ytm_manager.services.export_service import (
    ImportedPlaylist,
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
    TrackTitleDelegate,
)
from ytm_manager.ui.design.icons import icon
from ytm_manager.ui.design.stylesheet import build_stylesheet
from ytm_manager.ui.design.thumbnail_cache import ThumbnailCache
from ytm_manager.ui.design.tokens import DesignTokens, get_tokens
from ytm_manager.ui.dialogs.artists_dialog import ArtistsDialog
from ytm_manager.ui.dialogs.auth_dialog import AuthDialog
from ytm_manager.ui.dialogs.catalog_search_dialog import CatalogSearchDialog
from ytm_manager.ui.dialogs.duplicates_dialog import DuplicatesDialog
from ytm_manager.ui.dialogs.global_search_dialog import GlobalSearchDialog
from ytm_manager.ui.dialogs.import_dialog import ImportBackupDialog
from ytm_manager.ui.dialogs.ru_filter_dialog import RuFilterDialog
from ytm_manager.ui.dialogs.stats_dialog import StatisticsDialog, format_duration_human
from ytm_manager.ui.dialogs.transfer_dialog import (
    EditPlaylistDialog,
    NewPlaylistDialog,
    TransferTracksDialog,
)
from ytm_manager.ui.dialogs.unavailable_dialog import UnavailableTracksDialog
from ytm_manager.ui.models.track_model import (
    ROW_ID_ROLE,
    TRACK_ROLE,
    TrackFilterProxyModel,
    TrackTableModel,
)
from ytm_manager.ui.widgets.elided_label import ElidedLabel
from ytm_manager.ui.widgets.sidebar import PlaylistSidebar
from ytm_manager.ui.widgets.sync_panel import SyncActivityPanel
from ytm_manager.ui.widgets.toast_overlay import ToastOverlay
from ytm_manager.ui.widgets.web_player_window import EmbeddedYouTubeMusicPlayer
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

        self._demo_banner = QFrame()
        self._demo_banner.setObjectName("demoBanner")
        banner_layout = QHBoxLayout(self._demo_banner)
        banner_layout.setContentsMargins(
            self._tokens.space_4,
            self._tokens.space_2,
            self._tokens.space_4,
            self._tokens.space_2,
        )
        self._demo_banner_lbl = ElidedLabel()
        self._demo_banner_lbl.setObjectName("demoBannerLabel")
        banner_layout.addWidget(self._demo_banner_lbl, 1)
        self._connect_real_btn = QPushButton()
        self._connect_real_btn.setObjectName("smallActionButton")
        self._connect_real_btn.clicked.connect(self._open_auth_dialog)
        banner_layout.addWidget(self._connect_real_btn)
        root_vbox.addWidget(self._demo_banner)

        self._progress_bar = QProgressBar()
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setVisible(False)
        root_vbox.addWidget(self._progress_bar)

        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setChildrenCollapsible(False)
        self._splitter.setOpaqueResize(True)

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

        self._center_workspace = self._build_center_workspace()
        self._splitter.addWidget(self._center_workspace)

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

        self._status_bar = ToastOverlay(self._tokens, self._center_workspace)

    def _build_center_workspace(self) -> QWidget:
        t = self._tokens
        container = QWidget()
        container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        container.setMinimumWidth(t.px(540))
        vbox = QVBoxLayout(container)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)

        self._workspace_header = QFrame()
        self._workspace_header.setObjectName("workspaceHeader")
        self._header_layout = QHBoxLayout(self._workspace_header)

        title_col = QVBoxLayout()
        title_col.setSpacing(t.space_1)
        self._playlist_title_lbl = ElidedLabel()
        self._playlist_title_lbl.setObjectName("headlineTitle")
        self._playlist_title_lbl.setMinimumWidth(t.px(96))
        title_col.addWidget(self._playlist_title_lbl)

        self._playlist_meta_lbl = ElidedLabel()
        self._playlist_meta_lbl.setObjectName("mutedText")
        self._playlist_meta_lbl.setMinimumWidth(t.px(96))
        title_col.addWidget(self._playlist_meta_lbl)
        self._header_layout.addLayout(title_col, 1)

        self._sort_btn = QPushButton()
        self._sort_btn.clicked.connect(self._on_open_sort_menu)
        self._header_layout.addWidget(self._sort_btn)

        self._refresh_pl_btn = QPushButton()
        self._refresh_pl_btn.setObjectName("outlinedIconButton")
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

        self._toolbar_strip = QFrame()
        self._toolbar_strip.setObjectName("toolbarStrip")
        self._toolbar_layout = QHBoxLayout(self._toolbar_strip)

        self._track_search = QLineEdit()
        self._track_search.setObjectName("searchField")
        self._track_search.setClearButtonEnabled(True)
        self._track_search.setMinimumWidth(t.px(120))
        self._track_search.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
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

        self._empty_card = self._build_empty_state()
        vbox.addWidget(self._empty_card)

        self._loading_card = self._build_loading_state()
        self._loading_card.setVisible(False)
        vbox.addWidget(self._loading_card)

        self._track_model = TrackTableModel(self._tokens, self)
        self._proxy_model = TrackFilterProxyModel(self)
        self._proxy_model.setSourceModel(self._track_model)

        self._thumb_cache = ThumbnailCache(self._settings.thumbnail_cache_dir, self)
        self._title_delegate = TrackTitleDelegate(
            self._tokens,
            self._thumb_cache,
            show_thumbnails=self._settings.show_thumbnails,
            parent=self,
        )
        self._membership_delegate = PlaylistMembershipDelegate(self._tokens, self)
        self._status_delegate = SyncStatusDelegate(self._tokens, self)

        self._table = QTableView()
        self._table.setObjectName("trackTable")
        self._table.setModel(self._proxy_model)
        self._table.setItemDelegateForColumn(TrackTableModel.COL_TITLE, self._title_delegate)
        self._table.setItemDelegateForColumn(
            TrackTableModel.COL_PLAYLISTS, self._membership_delegate
        )
        self._table.setItemDelegateForColumn(TrackTableModel.COL_STATUS, self._status_delegate)
        self._thumb_cache.thumbnail_ready.connect(lambda _u: self._table.viewport().update())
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

        # Docked in-app official YouTube Music web player (lazy QWebEngineView, hidden until Play)
        auth_path = None if self._settings.demo_mode else self._settings.resolved_auth_path
        self._web_player = EmbeddedYouTubeMusicPlayer(
            tokens=self._tokens,
            profile_dir=self._settings.web_profile_dir,
            auth_path=auth_path,
            parent=container,
        )
        self._web_player.visibility_changed.connect(self._on_player_visibility_changed)
        vbox.addWidget(self._web_player)

        # Floating bottom selection bar (zero layout shift on click / double-click!)
        self._selection_bar = QFrame(container)
        self._selection_bar.setObjectName("selectionBar")
        shadow = QGraphicsDropShadowEffect(self._selection_bar)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 72))
        self._selection_bar.setGraphicsEffect(shadow)

        self._selection_layout = QHBoxLayout(self._selection_bar)

        self._selection_lbl = QLabel()
        self._selection_lbl.setObjectName("selectionLabel")
        self._selection_layout.addWidget(self._selection_lbl)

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

        self._selection_bar.hide()
        container.installEventFilter(self)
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
        QShortcut(QKeySequence("Ctrl+K"), self, self._on_open_catalog_search)
        QShortcut(QKeySequence("Ctrl+S"), self, self._on_push_pending)
        QShortcut(QKeySequence("Ctrl+R"), self, self._on_refresh_current_playlist)
        QShortcut(QKeySequence("Escape"), self, self._clear_selection)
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
                self._tokens.px(276),
                self._tokens.px(824),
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
        self._demo_banner_lbl.setText(tr("demo.banner"))
        self._connect_real_btn.setText(tr("common.connect_ytm"))
        self._sort_btn.setText(tr("header.sort"))
        self._refresh_pl_btn.setToolTip(tr("header.refresh_playlist_tip"))
        self._ru_filter_btn.setText(tr("header.ru_filter"))
        self._tools_btn.setText(tr("header.tools"))
        self._toggle_drawer_btn.setToolTip(tr("header.drawer_tip"))
        self._track_search.setPlaceholderText(tr("filters.search_tracks"))

        self._filter_chips["all"].setText(tr("filters.all"))
        self._filter_chips["pending"].setText(tr("filters.pending"))
        self._filter_chips["failed"].setText(tr("filters.failed"))
        self._filter_chips["synced"].setText(tr("filters.synced"))

        self._open_ytm_btn.setText(tr("selection.play"))
        self._open_ytm_btn.setToolTip(tr("selection.play_tip"))
        self._move_btn.setText(tr("selection.move"))
        self._copy_btn.setText(tr("selection.copy"))
        self._undo_sel_btn.setText(tr("selection.undo"))
        self._clear_sel_btn.setToolTip(tr("selection.clear_tip"))

        self._welcome_heading.setText(tr("onboarding.title"))
        self._welcome_desc.setText(tr("onboarding.desc"))
        self._welcome_connect_btn.setText(tr("common.connect_ytm"))
        self._welcome_demo_btn.setText(tr("common.open_demo"))

        self._loading_title_lbl.setText(tr("loading.title"))
        self._loading_hint_lbl.setText(tr("loading.hint"))

        self._track_model.retranslate()
        self._sidebar.retranslate_ui()
        self._sync_panel.retranslate_ui()
        if self._web_player is not None:
            self._web_player.apply_tokens(self._tokens)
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

        self._selection_layout.setContentsMargins(
            tokens.space_4, tokens.space_2, tokens.space_3, tokens.space_2
        )
        self._selection_layout.setSpacing(tokens.space_2)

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
        self._clear_sel_btn.setIcon(icon("close", c.on_surface_variant, ic_sm))
        self._clear_sel_btn.setIconSize(QSize(ic_sm, ic_sm))

        self._table.verticalHeader().setDefaultSectionSize(tokens.row_height)
        self._table.setColumnWidth(TrackTableModel.COL_INDEX, tokens.px(64))
        self._table.setColumnWidth(TrackTableModel.COL_ARTIST, tokens.px(156))
        self._table.setColumnWidth(TrackTableModel.COL_ALBUM, tokens.px(130))
        self._table.setColumnWidth(TrackTableModel.COL_PLAYLISTS, tokens.px(156))
        self._table.setColumnWidth(TrackTableModel.COL_DURATION, tokens.px(68))
        self._table.setColumnWidth(TrackTableModel.COL_STATUS, tokens.px(132))

        self._track_model.set_tokens(tokens)
        self._title_delegate.set_tokens(tokens)
        self._membership_delegate.set_tokens(tokens)
        self._status_delegate.set_tokens(tokens)
        self._status_bar.apply_tokens(tokens)
        self._center_workspace.setMinimumWidth(tokens.px(540))
        self._track_search.setMinimumWidth(tokens.px(120))
        self._playlist_title_lbl.setMinimumWidth(tokens.px(96))
        self._playlist_meta_lbl.setMinimumWidth(tokens.px(96))
        self._sidebar.apply_tokens(tokens)
        self._sync_panel.apply_tokens(tokens)
        if self._selection_bar.isVisible():
            self._position_selection_bar()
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

    def _on_toggle_thumbnails(self, enabled: bool) -> None:
        self._settings.show_thumbnails = enabled
        save_settings(self._settings)
        self._title_delegate.set_show_thumbnails(enabled)
        self._table.viewport().update()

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
            QMessageBox.critical(self, tr("common.auth_error"), str(exc))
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
                self._playlist_title_lbl.setText(tr("header.loading_playlists"))
                self._playlist_meta_lbl.setText(tr("header.fetching_server"))
            else:
                self._playlist_title_lbl.setText(tr("header.select_playlist"))
                self._playlist_meta_lbl.setText(tr("header.no_playlists_loaded"))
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

        has_liked_deltas = is_liked and any(
            t.sync_state != TrackSyncState.SYNCED for t in tracks
        )
        self._table.setColumnHidden(TrackTableModel.COL_STATUS, is_liked and not has_liked_deltas)

        has_any_album = any(bool(t.album) for t in tracks)
        self._table.setColumnHidden(
            TrackTableModel.COL_ALBUM,
            len(tracks) > 0 and not has_any_album,
        )

        unavailable_count = sum(1 for t in tracks if not t.is_available)
        self._filter_chips["unavailable"].setVisible(unavailable_count > 0)
        if unavailable_count > 0:
            self._filter_chips["unavailable"].setText(
                tr("filters.unavailable", count=unavailable_count)
            )
        elif self._filter_chips["unavailable"].isChecked():
            self._filter_chips["all"].setChecked(True)
            self._proxy_model.set_state_filter("all")

        self._filter_chips["unassigned"].setVisible(is_liked)
        self._filter_chips["assigned"].setVisible(is_liked)
        self._filter_chips["pending"].setVisible(not is_liked or has_liked_deltas)
        self._filter_chips["failed"].setVisible(not is_liked or playlist.failed_count > 0)
        self._filter_chips["synced"].setVisible(not is_liked)

        unassigned_count = 0
        if is_liked:
            unassigned_count = sum(1 for t in tracks if not memberships.get(t.video_id))
            assigned_count = len(tracks) - unassigned_count
            self._filter_chips["unassigned"].setText(
                tr("filters.unassigned", count=unassigned_count)
            )
            self._filter_chips["assigned"].setText(tr("filters.assigned", count=assigned_count))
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
        meta_parts = [tr("header.meta_cached", count=len(tracks))]
        total_secs = sum(max(0, t.duration_seconds) for t in tracks)
        if total_secs > 0:
            meta_parts.append(format_duration_human(total_secs))
        if is_liked:
            meta_parts.append(tr("header.meta_unassigned", count=unassigned_count))
        if unavailable_count > 0:
            meta_parts.append(tr("header.meta_unavailable", count=unavailable_count))
        if playlist.last_synced_at:
            synced_str = playlist.last_synced_at.astimezone().strftime("%H:%M:%S")
            meta_parts.append(tr("header.meta_updated", time=synced_str))
        if playlist.pending_count:
            meta_parts.append(tr("header.meta_pending", count=playlist.pending_count))
        if playlist.failed_count:
            meta_parts.append(tr("header.meta_failed", count=playlist.failed_count))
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
        if count == 0:
            self._selection_bar.hide()
            self._status_bar.set_bottom_offset(0)
            return

        playlist = (
            self._playlist_service.get_playlist(self._active_playlist_id)
            if self._active_playlist_id
            else None
        )
        editable = bool(playlist and playlist.is_editable)
        is_liked = bool(playlist and playlist.playlist_id == "LM")

        self._selection_lbl.setText(tr("selection.count", count=count))
        self._move_btn.setEnabled(editable and not self._busy)
        self._delete_btn.setEnabled((editable or is_liked) and not self._busy)
        self._delete_btn.setText(tr("selection.unlike" if is_liked else "common.delete"))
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
        self._selection_bar.show()
        self._position_selection_bar()

    def _position_selection_bar(self) -> None:
        parent = self._center_workspace
        player_h = (
            self._web_player.height()
            if self._web_player and self._web_player.isVisible()
            else 0
        )
        if parent is None or not self._selection_bar.isVisible():
            self._status_bar.set_bottom_offset(player_h)
            return
        max_w = max(240, parent.width() - self._tokens.space_6 * 2)
        self._selection_bar.setMaximumWidth(max_w)
        self._selection_bar.adjustSize()
        w = min(self._selection_bar.sizeHint().width(), max_w)
        h = self._selection_bar.sizeHint().height()
        x = max(self._tokens.space_4, (parent.width() - w) // 2)
        y = max(self._tokens.space_4, parent.height() - player_h - h - self._tokens.space_5)
        self._selection_bar.setGeometry(x, y, w, h)
        self._selection_bar.raise_()
        self._status_bar.set_bottom_offset(player_h + h + self._tokens.space_3)

    def _on_player_visibility_changed(self, _visible: bool) -> None:
        self._position_selection_bar()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt override)
        if (
            watched is getattr(self, "_center_workspace", None)
            and event.type() == QEvent.Type.Resize
            and self._selection_bar.isVisible()
        ):
            self._position_selection_bar()
        return super().eventFilter(watched, event)

    def _clear_selection(self) -> None:
        if self._table.selectionModel():
            self._table.selectionModel().clearSelection()
        self._selection_bar.hide()
        player_h = (
            self._web_player.height()
            if self._web_player and self._web_player.isVisible()
            else 0
        )
        self._status_bar.set_bottom_offset(player_h)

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

        menu = QMenu(self)

        first_track = self._repo.get_track(row_ids[0])
        if first_track is not None:
            act_play = QAction(tr("table.ctx.play", title=first_track.title), self)
            act_play.triggered.connect(
                lambda _=False, t=first_track: self._open_track_in_player(t)
            )
            menu.addAction(act_play)

            act_open = QAction(tr("table.ctx.open_external"), self)
            act_open.triggered.connect(
                lambda _=False, t=first_track: self._open_track_in_external_browser(t)
            )
            menu.addAction(act_open)

            primary_artist = first_track.artists.split(",")[0].strip()
            if primary_artist:
                safe_artist = primary_artist.replace("&", "&&")
                act_sel_artist = QAction(
                    tr("table.ctx.select_artist", artist=safe_artist),
                    self,
                )
                act_sel_artist.triggered.connect(
                    lambda _=False, a=primary_artist: self._select_tracks_by_artist(a)
                )
                menu.addAction(act_sel_artist)
            menu.addSeparator()

        act_move = QAction(tr("table.ctx.move", count=len(row_ids)), self)
        act_move.setEnabled(editable and not self._busy)
        act_move.triggered.connect(lambda: self._on_transfer_selected("move"))
        menu.addAction(act_move)

        act_copy = QAction(tr("table.ctx.copy", count=len(row_ids)), self)
        act_copy.setEnabled(not self._busy)
        act_copy.triggered.connect(lambda: self._on_transfer_selected("copy"))
        menu.addAction(act_copy)

        menu.addSeparator()

        del_key = "table.ctx.unlike" if is_liked else "table.ctx.remove"
        act_del = QAction(tr(del_key, count=len(row_ids)), self)
        act_del.setEnabled((editable or is_liked) and not self._busy)
        act_del.triggered.connect(self._on_delete_selected)
        menu.addAction(act_del)

        act_undo = QAction(tr("selection.undo"), self)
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

        act_dupes = QAction(tr("menu.tools.duplicates"), self)
        act_dupes.setEnabled(playlist.is_editable and not self._busy)
        act_dupes.triggered.connect(self._on_find_duplicates)
        menu.addAction(act_dupes)

        act_unavail = QAction(tr("menu.tools.unavailable"), self)
        act_unavail.setEnabled(not self._busy)
        act_unavail.triggered.connect(self._on_find_unavailable)
        menu.addAction(act_unavail)

        act_artists = QAction(tr("menu.tools.artists"), self)
        act_artists.triggered.connect(self._on_open_artists_dialog)
        menu.addAction(act_artists)

        act_search = QAction(tr("menu.tools.global_search"), self)
        act_search.triggered.connect(self._on_open_global_search)
        menu.addAction(act_search)

        act_catalog = QAction(tr("menu.tools.catalog_search"), self)
        act_catalog.setEnabled(not self._busy and self._sync_service is not None)
        act_catalog.triggered.connect(self._on_open_catalog_search)
        menu.addAction(act_catalog)

        act_stats = QAction(tr("menu.tools.stats"), self)
        act_stats.triggered.connect(self._on_open_statistics)
        menu.addAction(act_stats)

        menu.addSeparator()

        act_thumbs = QAction(tr("menu.tools.show_thumbnails"), self)
        act_thumbs.setCheckable(True)
        act_thumbs.setChecked(self._settings.show_thumbnails)
        act_thumbs.toggled.connect(self._on_toggle_thumbnails)
        menu.addAction(act_thumbs)

        menu.addSeparator()

        act_import = QAction(tr("menu.tools.import_backup"), self)
        act_import.setEnabled(not self._busy)
        act_import.triggered.connect(self._on_import_backup)
        menu.addAction(act_import)

        act_exp_pl = QAction(tr("menu.tools.export_playlist"), self)
        act_exp_pl.triggered.connect(lambda: self._on_export_playlist(playlist.playlist_id))
        menu.addAction(act_exp_pl)

        act_exp_all = QAction(tr("menu.tools.export_library"), self)
        act_exp_all.triggered.connect(self._on_export_library)
        menu.addAction(act_exp_all)

        if playlist.is_editable and self._sync_service is not None:
            menu.addSeparator()
            act_edit = QAction(tr("menu.tools.edit_playlist"), self)
            act_edit.setEnabled(not self._busy)
            act_edit.triggered.connect(lambda: self._on_edit_playlist(playlist.playlist_id))
            menu.addAction(act_edit)

            act_delete = QAction(tr("menu.tools.delete_playlist"), self)
            act_delete.setEnabled(not self._busy)
            act_delete.triggered.connect(lambda: self._on_delete_playlist(playlist.playlist_id))
            menu.addAction(act_delete)

        pos = self._tools_btn.mapToGlobal(QPoint(0, self._tools_btn.height()))
        menu.exec(pos)

    def _on_open_global_search(self) -> None:
        dlg = GlobalSearchDialog(
            self._tokens,
            self._playlist_service,
            on_play_hit=lambda hit: self._open_track_in_player(hit.track),
            on_stop_track=self._web_player.stop_and_hide,
            parent=self,
        )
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
            self._status_bar.showMessage(
                tr("status.staged_global_removals", count=total_ops),
                5000,
            )
            self._maybe_auto_sync()

    def _on_open_catalog_search(self) -> None:
        if self._sync_service is None or self._busy:
            return
        playlists = self._playlist_service.list_playlists()
        dlg = CatalogSearchDialog(
            tokens=self._tokens,
            provider=self._sync_service.provider,
            playlists=playlists,
            active_playlist_id=self._active_playlist_id,
            on_play_track=self._on_play_catalog_track,
            on_stop_track=self._web_player.stop_and_hide,
            parent=self,
        )
        if dlg.exec() != CatalogSearchDialog.DialogCode.Accepted:
            return
        if not dlg.selected_tracks or not dlg.target_playlist_id:
            return

        ops = self._playlist_service.stage_add_catalog_tracks(
            dlg.target_playlist_id,
            dlg.selected_tracks,
            source_label="YouTube Music",
            skip_duplicates=dlg.skip_duplicates,
        )
        self._reload_ui_from_cache()
        self._status_bar.showMessage(tr("status.staged_catalog_add", count=len(ops)), 5000)
        self._maybe_auto_sync()

    def _on_play_catalog_track(self, track: CatalogTrack) -> None:
        if self._settings.demo_mode or track.video_id.startswith("vid_"):
            self._status_bar.showMessage(tr("demo.no_links"), 4000)
            return
        url = build_youtube_music_url(track.video_id)
        self._web_player.open_track(url, title=track.title, artists=track.artists)

    def _on_open_statistics(self) -> None:
        playlist_stats = (
            self._playlist_service.compute_playlist_stats(self._active_playlist_id)
            if self._active_playlist_id
            else None
        )
        library_stats = self._playlist_service.compute_library_stats()
        dlg = StatisticsDialog(
            tokens=self._tokens,
            playlist_stats=playlist_stats,
            library_stats=library_stats,
            parent=self,
        )
        if dlg.exec() == StatisticsDialog.DialogCode.Accepted and dlg.selected_artist:
            self._select_by_artist(dlg.selected_artist)

    def _on_import_backup(self) -> None:
        if self._busy:
            return
        playlists = self._playlist_service.list_playlists()
        dlg = ImportBackupDialog(
            tokens=self._tokens,
            playlists=playlists,
            active_playlist_id=self._active_playlist_id,
            can_create_playlists=self._sync_service is not None,
            parent=self,
        )
        if dlg.exec() != ImportBackupDialog.DialogCode.Accepted or not dlg.selected_playlists:
            return

        if not dlg.create_new_playlists and dlg.target_playlist_id:
            all_tracks = [t for pl in dlg.selected_playlists for t in pl.tracks]
            ops = self._playlist_service.stage_add_catalog_tracks(
                dlg.target_playlist_id,
                all_tracks,
                source_label="Backup",
                skip_duplicates=dlg.skip_duplicates,
            )
            self._reload_ui_from_cache()
            self._status_bar.showMessage(
                tr("status.staged_import_existing", count=len(ops)),
                5000,
            )
            self._maybe_auto_sync()
            return

        if self._sync_service is None:
            return

        imported_list: list[ImportedPlaylist] = list(dlg.selected_playlists)
        sync_svc = self._sync_service

        def _create_and_stage() -> tuple[int, int, str | None]:
            created_count = 0
            staged_tracks = 0
            last_pid: str | None = None
            for item in imported_list:
                created = sync_svc.create_playlist(
                    title=item.title,
                    description=item.description,
                    privacy=item.privacy if item.privacy in ("PRIVATE", "UNLISTED", "PUBLIC")
                    else "PRIVATE",
                )
                created_count += 1
                last_pid = created.playlist_id
                ops = self._playlist_service.stage_add_catalog_tracks(
                    created.playlist_id,
                    item.tracks,
                    source_label="Backup",
                    skip_duplicates=False,
                )
                staged_tracks += len(ops)
            return created_count, staged_tracks, last_pid

        def _on_done(result: tuple[int, int, str | None]) -> None:
            created_cnt, tracks_cnt, last_pid = result
            if last_pid:
                self._active_playlist_id = last_pid
            self._reload_ui_from_cache()
            self._status_bar.showMessage(
                tr("status.import_created", playlists=created_cnt, tracks=tracks_cnt),
                6000,
            )
            self._maybe_auto_sync()

        self._run_async(
            _create_and_stage,
            busy_message=tr("status.importing_creating", count=len(imported_list)),
            on_done=_on_done,
        )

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
            self._status_bar.showMessage(
                tr("status.selected_by_artist", artist=artist_name, count=len(matched)),
                4000,
            )

    def _on_find_unavailable(self) -> None:
        if not self._active_playlist_id or self._busy:
            return
        playlist = self._playlist_service.get_playlist(self._active_playlist_id)
        if playlist is None:
            return
        unavailable = self._playlist_service.find_unavailable_tracks(self._active_playlist_id)
        if not unavailable:
            QMessageBox.information(
                self,
                tr("dialog.unavailable.none_title"),
                tr("dialog.unavailable.none_body", playlist=playlist.title),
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
        self._status_bar.showMessage(tr("status.staged_unavailable", count=len(ops)), 5000)
        self._maybe_auto_sync()

    def _on_export_playlist(self, playlist_id: str) -> None:
        playlist = self._playlist_service.get_playlist(playlist_id)
        if playlist is None:
            return
        tracks = self._playlist_service.list_tracks(playlist_id)
        safe_name = (
            "".join(
                ch if ch.isalnum() or ch in (" ", "-", "_") else "_" for ch in playlist.title
            ).strip()
            or "playlist"
        )

        path_str, selected_filter = QFileDialog.getSaveFileName(
            self,
            tr("dialog.export.playlist_title"),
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
            tr("status.exported_playlist", count=count, filename=out_path.name),
            6000,
        )

    def _on_export_library(self) -> None:
        playlists = self._playlist_service.list_playlists()
        if not playlists:
            return
        path_str, selected_filter = QFileDialog.getSaveFileName(
            self,
            tr("dialog.export.library_title"),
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
            tr(
                "status.exported_library",
                playlists=len(playlists),
                tracks=count,
                filename=out_path.name,
            ),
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
                self._status_bar.showMessage(
                    tr("status.playlist_updated", title=updated.title),
                    5000,
                ),
            ),
            tr("status.updating_playlist", title=dlg.playlist_title),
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

        answer = QMessageBox.question(
            self,
            tr("dialog.playlist.delete_title"),
            tr("dialog.playlist.delete_body", title=playlist.title, count=playlist.track_count),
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
                    tr("status.playlist_deleted", title=deleted_title),
                    5000,
                ),
            ),
            tr("status.deleting_playlist", title=playlist.title),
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
            QMessageBox.warning(self, tr("common.action_unavailable"), str(exc))
            return

        self._clear_selection()
        self._reload_ui_from_cache()
        status_key = (
            "status.staged_unlikes"
            if self._active_playlist_id == "LM"
            else "status.staged_removals"
        )
        self._status_bar.showMessage(tr(status_key, count=len(ops)), 5000)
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
        try:
            if mode == "move":
                ops = self._playlist_service.stage_move_tracks(
                    source_pid,
                    dlg.selected_playlist_id,
                    row_ids,
                    skip_duplicates=skip_dupes,
                )
                msg = tr("status.staged_moves", count=len(ops))
            else:
                ops = self._playlist_service.stage_copy_tracks(
                    source_pid,
                    dlg.selected_playlist_id,
                    row_ids,
                    skip_duplicates=skip_dupes,
                )
                skipped = len(row_ids) - len(ops)
                if skipped > 0:
                    msg = tr("status.staged_copies_skipped", count=len(ops), skipped=skipped)
                else:
                    msg = tr("status.staged_copies", count=len(ops))
        except YtmManagerError as exc:
            QMessageBox.warning(self, tr("common.action_unavailable"), str(exc))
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
        if not duplicates:
            QMessageBox.information(
                self,
                tr("dialog.duplicates.none_title"),
                tr("dialog.duplicates.none_body", playlist=playlist.title),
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
        self._status_bar.showMessage(tr("status.staged_dupes", count=len(ops)), 5000)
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
            self._status_bar.showMessage(tr("status.staged_ru", count=len(ops)), 6000)
            self._maybe_auto_sync()
        else:
            self._select_rows_by_id(set(dlg.selected_row_ids))
            self._status_bar.showMessage(
                tr("status.selected_in_table", count=len(dlg.selected_row_ids)),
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

    def _ensure_web_player(self) -> EmbeddedYouTubeMusicPlayer:
        return self._web_player

    def _open_track_in_player(self, track: PlaylistTrack) -> None:
        if track.video_id.startswith("vid_"):
            self._status_bar.showMessage(tr("demo.no_links"), 5000)
            return
        url = build_youtube_music_url(track.video_id, track.playlist_id)
        self._web_player.open_track(track, url)
        self._status_bar.showMessage(tr("status.opened_player", title=track.title), 4000)

    def _open_track_in_external_browser(self, track: PlaylistTrack) -> None:
        if track.video_id.startswith("vid_"):
            self._status_bar.showMessage(tr("demo.no_links"), 5000)
            return
        url = build_youtube_music_url(track.video_id, track.playlist_id)
        QDesktopServices.openUrl(QUrl(url))
        self._status_bar.showMessage(tr("status.opened_external", title=track.title), 4000)

    def _on_discard_selected(self) -> None:
        if self._busy:
            return
        row_ids = self._selected_row_ids()
        if not row_ids:
            return
        reverted = self._playlist_service.discard_operations_for_rows(row_ids)
        if reverted:
            self._reload_ui_from_cache()
            self._status_bar.showMessage(tr("status.discarded_count", count=reverted), 4000)

    def _on_discard_single_op(self, op_id: str) -> None:
        if self._busy:
            return
        if self._playlist_service.discard_operation(op_id):
            self._reload_ui_from_cache()
            self._status_bar.showMessage(tr("status.discarded_single"), 3000)

    def _on_discard_all_pending(self) -> None:
        if self._busy:
            return
        count = self._playlist_service.discard_all_pending()
        if count:
            self._reload_ui_from_cache()
            self._status_bar.showMessage(tr("status.discarded_all", count=count), 4000)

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
        self._status_bar.showMessage(tr("status.history_cleared", count=removed), 3000)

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
                self._status_bar.showMessage(message, persistent=True)
                self._loading_step_lbl.setText(message)
            if not has_data:
                self._playlist_title_lbl.setText(tr("header.loading_playlists"))
                self._playlist_meta_lbl.setText(tr("header.fetching_server"))
        else:
            self._status_bar.clear()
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
        self._status_bar.showMessage(message, persistent=True)
        self._loading_step_lbl.setText(message)
        self._reload_sync_panel()

    def _on_worker_done(self, result: Any, callback: Callable[[Any], None]) -> None:
        self._set_busy(False)
        callback(result)

    def _on_worker_error(self, error_msg: str) -> None:
        self._set_busy(False)
        self._reload_ui_from_cache()
        self._status_bar.showMessage(tr("common.operation_error"), 5000)
        QMessageBox.critical(self, tr("common.sync_error"), error_msg)

    def _on_session_expired(self, detail_msg: str) -> None:
        self._set_busy(False)
        self._reload_ui_from_cache()
        self._status_bar.showMessage(tr("session.expired_title"), 8000)
        answer = QMessageBox.warning(
            self,
            tr("session.expired_title"),
            f"{tr('session.expired_body')}\n\n{detail_msg}",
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
            tr("header.loading_playlists"),
            pass_progress=True,
        )

    def _after_pull_all(self, playlists: list[Playlist]) -> None:
        self._reload_ui_from_cache()
        self._status_bar.showMessage(tr("status.loaded_playlists", count=len(playlists)), 5000)

    def _on_open_sort_menu(self) -> None:
        if not self._active_playlist_id:
            return
        playlist = self._playlist_service.get_playlist(self._active_playlist_id)
        if playlist is None:
            return

        menu = QMenu(self)

        local_hdr = menu.addAction(tr("menu.sort.local_header"))
        local_hdr.setEnabled(False)

        act_pos_asc = QAction(tr("menu.sort.pos_asc"), self)
        act_pos_asc.triggered.connect(
            lambda: self._table.sortByColumn(TrackTableModel.COL_INDEX, Qt.SortOrder.AscendingOrder)
        )
        menu.addAction(act_pos_asc)

        act_pos_desc = QAction(tr("menu.sort.pos_desc"), self)
        act_pos_desc.triggered.connect(
            lambda: self._table.sortByColumn(
                TrackTableModel.COL_INDEX, Qt.SortOrder.DescendingOrder
            )
        )
        menu.addAction(act_pos_desc)

        act_title = QAction(tr("menu.sort.title_asc"), self)
        act_title.triggered.connect(
            lambda: self._table.sortByColumn(TrackTableModel.COL_TITLE, Qt.SortOrder.AscendingOrder)
        )
        menu.addAction(act_title)

        act_artist = QAction(tr("menu.sort.artist_asc"), self)
        act_artist.triggered.connect(
            lambda: self._table.sortByColumn(
                TrackTableModel.COL_ARTIST, Qt.SortOrder.AscendingOrder
            )
        )
        menu.addAction(act_artist)

        menu.addSeparator()

        can_server_sort = bool(playlist.is_editable and self._sync_service is not None)
        srv_hdr = menu.addAction(
            tr("menu.sort.server_header" if can_server_sort else "menu.sort.server_unavailable")
        )
        srv_hdr.setEnabled(False)

        server_options: tuple[tuple[str, PlaylistSortMode], ...] = (
            ("menu.sort.server_newest_first", PlaylistSortMode.NEWEST_FIRST),
            ("menu.sort.server_newest_last", PlaylistSortMode.NEWEST_LAST),
            ("menu.sort.server_title", PlaylistSortMode.TITLE),
            ("menu.sort.server_artist", PlaylistSortMode.ARTIST),
            ("menu.sort.server_manual", PlaylistSortMode.MANUAL),
        )
        for key, mode in server_options:
            act = QAction(tr(key), self)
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
            tr("status.applying_sort"),
            pid,
            sort_mode,
        )

    def _after_server_sort(self, tracks: list[Any]) -> None:
        self._table.sortByColumn(TrackTableModel.COL_INDEX, Qt.SortOrder.AscendingOrder)
        self._reload_ui_from_cache()
        self._status_bar.showMessage(tr("status.sort_applied", count=len(tracks)), 5000)

    def _on_refresh_current_playlist(self) -> None:
        if self._sync_service is None or not self._active_playlist_id:
            return
        pid = self._active_playlist_id
        self._run_background(
            self._sync_service.pull_playlist,
            lambda tracks: (
                self._reload_ui_from_cache(),
                self._status_bar.showMessage(
                    tr("status.refreshed_playlist", count=len(tracks)),
                    4000,
                ),
            ),
            tr("status.refreshing_playlist"),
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
            tr("status.creating_playlist", title=dlg.playlist_title),
            dlg.playlist_title,
            dlg.playlist_description,
            dlg.playlist_privacy,
        )

    def _after_playlist_created(self, created: Playlist) -> None:
        self._active_playlist_id = created.playlist_id
        self._reload_ui_from_cache()
        self._status_bar.showMessage(tr("status.playlist_created", title=created.title), 5000)

    def _on_push_pending(self) -> None:
        if self._sync_service is None:
            self._open_auth_dialog()
            return
        summary = self._playlist_service.get_sync_summary()
        if summary.pending == 0:
            self._status_bar.showMessage(tr("sync.all_synced_btn"), 3000)
            return

        self._run_background(
            self._sync_service.push_pending,
            self._after_push_pending,
            tr("status.pushing_changes", count=summary.pending),
            pass_progress=True,
        )

    def _after_push_pending(self, report: PushReport) -> None:
        self._reload_ui_from_cache()
        if report.session_expired:
            self._on_session_expired("HTTP 401/403 during sync push.")
            return
        if report.failed == 0:
            self._status_bar.showMessage(
                tr("status.push_all_accepted", accepted=report.accepted, total=report.total),
                6000,
            )
        else:
            self._status_bar.showMessage(
                tr("status.push_partial", accepted=report.accepted, failed=report.failed),
                8000,
            )

    def closeEvent(self, event: Any) -> None:
        self._persist_window_state()
        if self._web_player is not None:
            self._web_player.shutdown()
            self._web_player = None
        self._repo.close()
        super().closeEvent(event)
