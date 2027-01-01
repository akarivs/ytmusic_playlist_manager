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

from ytm_manager.config.settings import AppSettings, ThemeMode, save_settings
from ytm_manager.domain.exceptions import AuthError, YtmManagerError
from ytm_manager.domain.models import Playlist, PlaylistSortMode, PlaylistTrack, TrackSyncState
from ytm_manager.domain.ru_filter import load_ru_rules
from ytm_manager.infrastructure.storage.repository import PlaylistRepository
from ytm_manager.infrastructure.youtube.client import YTMusicProvider
from ytm_manager.infrastructure.youtube.demo_provider import DemoMusicProvider
from ytm_manager.infrastructure.youtube.protocol import MusicProvider
from ytm_manager.services.playlist_service import PlaylistService
from ytm_manager.services.sync_service import PushReport, SyncService
from ytm_manager.ui.delegates.status_delegate import (
    PlaylistMembershipDelegate,
    SyncStatusDelegate,
)
from ytm_manager.ui.design.icons import icon
from ytm_manager.ui.design.stylesheet import build_stylesheet
from ytm_manager.ui.design.tokens import DesignTokens, get_tokens
from ytm_manager.ui.dialogs.auth_dialog import AuthDialog
from ytm_manager.ui.dialogs.duplicates_dialog import DuplicatesDialog
from ytm_manager.ui.dialogs.ru_filter_dialog import RuFilterDialog
from ytm_manager.ui.dialogs.transfer_dialog import NewPlaylistDialog, TransferTracksDialog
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
    """Build official YouTube Music watch URL for opening in the user's browser."""
    base = f"https://music.youtube.com/watch?v={video_id}"
    if playlist_id and not playlist_id.startswith("PL_DEMO_"):
        return f"{base}&list={playlist_id}"
    return base


class MainWindow(QMainWindow):
    """Primary desktop window coordinating playlists, bulk edits, and live server sync."""

    def __init__(
        self,
        settings: AppSettings,
        repository: PlaylistRepository,
        provider: MusicProvider | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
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
        self.resize(self._tokens.px(1440), self._tokens.px(880))
        self.setMinimumSize(self._tokens.px(1140), self._tokens.px(680))

        self._build_ui()
        self._bind_shortcuts()
        self._apply_design_tokens(self._tokens)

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
        banner_lbl = QLabel(
            "Demo-режим (локальна симуляція сервера) — безпечно тестуйте масові дії "
            "та синхронізацію."
        )
        banner_lbl.setObjectName("demoBannerLabel")
        banner_layout.addWidget(banner_lbl)
        banner_layout.addStretch(1)
        connect_real_btn = QPushButton("Підключити YouTube Music")
        connect_real_btn.setObjectName("smallActionButton")
        connect_real_btn.clicked.connect(self._open_auth_dialog)
        banner_layout.addWidget(connect_real_btn)
        root_vbox.addWidget(self._demo_banner)

        # Subtle indeterminate/determinate progress bar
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
        self._sidebar.account_requested.connect(self._open_auth_dialog)
        self._sidebar.theme_toggle_requested.connect(self._on_toggle_theme)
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
        self._splitter.setSizes([
            self._tokens.px(268),
            self._tokens.px(832),
            self._tokens.px(340),
        ])

        root_vbox.addWidget(self._splitter, 1)
        self.setCentralWidget(root_widget)

        # Status Bar
        self._status_bar = QStatusBar()
        self.setStatusBar(self._status_bar)
        self._status_bar.showMessage("Готово")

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
        self._playlist_title_lbl = QLabel("Оберіть плейлист")
        self._playlist_title_lbl.setObjectName("headlineTitle")
        title_col.addWidget(self._playlist_title_lbl)

        self._playlist_meta_lbl = QLabel("Підключіть акаунт YouTube Music або відкрийте Demo-режим")
        self._playlist_meta_lbl.setObjectName("mutedText")
        title_col.addWidget(self._playlist_meta_lbl)
        self._header_layout.addLayout(title_col, 1)

        self._sort_btn = QPushButton("Сортування")
        self._sort_btn.setToolTip(
            "Сортування перегляду або зміна порядку на сервері YouTube Music "
            "(зокрема за датою додавання)"
        )
        self._sort_btn.clicked.connect(self._on_open_sort_menu)
        self._header_layout.addWidget(self._sort_btn)

        self._refresh_pl_btn = QPushButton("Оновити")
        self._refresh_pl_btn.setToolTip("Завантажити актуальний список треків із сервера (Ctrl+R)")
        self._refresh_pl_btn.clicked.connect(self._on_refresh_current_playlist)
        self._header_layout.addWidget(self._refresh_pl_btn)

        self._dedupe_btn = QPushButton("Дублікати")
        self._dedupe_btn.setToolTip("Знайти та видалити однакові треки у цьому плейлисті")
        self._dedupe_btn.clicked.connect(self._on_find_duplicates)
        self._header_layout.addWidget(self._dedupe_btn)

        self._ru_filter_btn = QPushButton("Фільтр RU")
        self._ru_filter_btn.setToolTip(
            "Знайти російськомовні та російські треки для перевірки й видалення"
        )
        self._ru_filter_btn.clicked.connect(self._on_open_ru_filter)
        self._header_layout.addWidget(self._ru_filter_btn)

        self._toggle_drawer_btn = QPushButton()
        self._toggle_drawer_btn.setObjectName("iconButton")
        self._toggle_drawer_btn.setCheckable(True)
        self._toggle_drawer_btn.setChecked(self._settings.show_sync_drawer)
        self._toggle_drawer_btn.setToolTip("Показати / приховати панель синхронізації")
        self._toggle_drawer_btn.toggled.connect(self._on_toggle_drawer)
        self._header_layout.addWidget(self._toggle_drawer_btn)

        vbox.addWidget(self._workspace_header)

        # Toolbar Strip (Search + Filter Chips)
        self._toolbar_strip = QFrame()
        self._toolbar_strip.setObjectName("toolbarStrip")
        self._toolbar_layout = QHBoxLayout(self._toolbar_strip)

        self._track_search = QLineEdit()
        self._track_search.setObjectName("searchField")
        self._track_search.setPlaceholderText(
            "Пошук треків за назвою, виконавцем або альбомом… (Ctrl+F)"
        )
        self._track_search.setClearButtonEnabled(True)
        self._track_search.textChanged.connect(self._on_search_changed)
        self._toolbar_layout.addWidget(self._track_search, 1)

        # Segmented filter container (distinct visual family from action buttons)
        self._filter_frame = QFrame()
        self._filter_frame.setObjectName("filterGroup")
        filter_layout = QHBoxLayout(self._filter_frame)
        filter_layout.setContentsMargins(t.px(3), t.px(3), t.px(3), t.px(3))
        filter_layout.setSpacing(t.px(2))

        self._filter_group = QButtonGroup(self)
        self._filter_group.setExclusive(True)
        self._filter_chips: dict[str, QPushButton] = {}
        for key, label in (
            ("all", "Усі"),
            ("unassigned", "Без плейлиста"),
            ("assigned", "У плейлистах"),
            ("pending", "Очікують"),
            ("failed", "Помилки"),
            ("synced", "Синхр."),
        ):
            chip = QPushButton(label)
            chip.setObjectName("chipButton")
            chip.setCheckable(True)
            chip.setChecked(key == "all")
            if key in ("unassigned", "assigned"):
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

        self._selection_lbl = QLabel("Обрано: 0")
        self._selection_lbl.setObjectName("selectionLabel")
        self._selection_layout.addWidget(self._selection_lbl)
        self._selection_layout.addStretch(1)

        self._open_ytm_btn = QPushButton("Слухати")
        self._open_ytm_btn.setObjectName("tonalButton")
        self._open_ytm_btn.setToolTip(
            "Відкрити обраний трек у вбудованому вікні YouTube Music (подвійний клік / Enter)"
        )
        self._open_ytm_btn.clicked.connect(self._on_open_selected_in_browser)
        self._selection_layout.addWidget(self._open_ytm_btn)

        self._move_btn = QPushButton("Перемістити…")
        self._move_btn.setObjectName("tonalButton")
        self._move_btn.clicked.connect(lambda: self._on_transfer_selected("move"))
        self._selection_layout.addWidget(self._move_btn)

        self._copy_btn = QPushButton("Копіювати…")
        self._copy_btn.setObjectName("tonalButton")
        self._copy_btn.clicked.connect(lambda: self._on_transfer_selected("copy"))
        self._selection_layout.addWidget(self._copy_btn)

        self._delete_btn = QPushButton("Видалити")
        self._delete_btn.setObjectName("dangerTonalButton")
        self._delete_btn.clicked.connect(self._on_delete_selected)
        self._selection_layout.addWidget(self._delete_btn)

        self._undo_sel_btn = QPushButton("Скасувати зміни")
        self._undo_sel_btn.setObjectName("textButton")
        self._undo_sel_btn.setToolTip(
            "Відмінити несинхронізовані зміни для обраних треків (Ctrl+Z)"
        )
        self._undo_sel_btn.clicked.connect(self._on_discard_selected)
        self._selection_layout.addWidget(self._undo_sel_btn)

        self._clear_sel_btn = QPushButton()
        self._clear_sel_btn.setObjectName("iconButton")
        self._clear_sel_btn.setToolTip("Зняти виділення")
        self._clear_sel_btn.clicked.connect(self._clear_selection)
        self._selection_layout.addWidget(self._clear_sel_btn)

        self._selection_wrapper_layout.addWidget(self._selection_bar)
        self._selection_bar_wrapper.setVisible(False)
        vbox.addWidget(self._selection_bar_wrapper)

        # Empty State Onboarding Card (shown only when idle & no playlists loaded)
        self._empty_card = self._build_empty_state()
        vbox.addWidget(self._empty_card)

        # Initial Library Loading Card (replaces onboarding card while downloading playlists)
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

        heading = QLabel("Ласкаво просимо до YTM Playlist Studio")
        heading.setObjectName("headlineTitle")
        cl.addWidget(heading)

        desc = QLabel(
            "Керуйте плейлистами YouTube Music на великому екрані: масово видаляйте треки, "
            "переносьте їх між плейлистами, прибирайте дублікати та завжди бачте, які локальні "
            "зміни вже прийнято сервером."
        )
        desc.setObjectName("mutedText")
        desc.setWordWrap(True)
        cl.addWidget(desc)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(t.space_2)

        connect_btn = QPushButton("Підключити YouTube Music")
        connect_btn.setObjectName("primaryButton")
        connect_btn.clicked.connect(self._open_auth_dialog)
        btn_row.addWidget(connect_btn)

        demo_btn = QPushButton("Відкрити Demo-режим")
        demo_btn.setObjectName("tonalButton")
        demo_btn.clicked.connect(self._activate_demo_mode)
        btn_row.addWidget(demo_btn)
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

        self._loading_title_lbl = QLabel("Завантаження бібліотеки…")
        self._loading_title_lbl.setObjectName("headlineTitle")
        cl.addWidget(self._loading_title_lbl)

        self._loading_step_lbl = QLabel(
            "Підключення до YouTube Music та отримання списку плейлистів…"
        )
        self._loading_step_lbl.setObjectName("mutedText")
        self._loading_step_lbl.setWordWrap(True)
        cl.addWidget(self._loading_step_lbl)

        self._loading_progress_bar = QProgressBar()
        self._loading_progress_bar.setTextVisible(False)
        self._loading_progress_bar.setRange(0, 0)
        cl.addWidget(self._loading_progress_bar)

        hint = QLabel(
            "Плейлисти й треки зберігаються в локальному SQLite-кеші — "
            "наступні запуски відкриватимуться миттєво."
        )
        hint.setObjectName("captionText")
        hint.setWordWrap(True)
        cl.addWidget(hint)

        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(card)
        h.addStretch(1)
        v.addLayout(h)
        v.addStretch(1)
        return wrapper

    def _bind_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+F"), self, self._track_search.setFocus)
        QShortcut(QKeySequence("Ctrl+S"), self, self._on_push_pending)
        QShortcut(QKeySequence("Ctrl+R"), self, self._on_refresh_current_playlist)
        QShortcut(QKeySequence("Delete"), self._table, self._on_delete_selected)
        QShortcut(QKeySequence("Return"), self._table, self._on_open_selected_in_browser)
        QShortcut(QKeySequence("Ctrl+Z"), self, self._on_discard_selected)
        QShortcut(QKeySequence("Ctrl++"), self, lambda: self._step_scale(1))
        QShortcut(QKeySequence("Ctrl+="), self, lambda: self._step_scale(1))
        QShortcut(QKeySequence("Ctrl+-"), self, lambda: self._step_scale(-1))

    # ------------------------------------------------------------------
    # Design Tokens & Live HiDPI Re-theming
    # ------------------------------------------------------------------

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
        self._header_layout.setSpacing(tokens.space_3)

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
        self._dedupe_btn.setIcon(icon("dedupe", c.on_surface_variant, ic_sm))
        self._dedupe_btn.setIconSize(QSize(ic_sm, ic_sm))
        self._ru_filter_btn.setIcon(icon("shield", c.on_surface_variant, ic_sm))
        self._ru_filter_btn.setIconSize(QSize(ic_sm, ic_sm))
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

        # Table metrics tuned so Track Title gets maximum readable space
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
            QMessageBox.critical(self, "Помилка авторизації", str(exc))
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
                self._playlist_title_lbl.setText("Завантаження плейлистів…")
                self._playlist_meta_lbl.setText("Отримуємо дані з сервера YouTube Music")
            else:
                self._playlist_title_lbl.setText("Оберіть плейлист")
                self._playlist_meta_lbl.setText("Немає завантажених плейлистів")
            self._track_model.set_tracks([])
            self._sort_btn.setEnabled(False)
            self._refresh_pl_btn.setEnabled(False)
            self._dedupe_btn.setEnabled(False)
            self._ru_filter_btn.setEnabled(False)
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
        # On read-only Liked Songs, replace the redundant Sync Status column with Playlists
        self._table.setColumnHidden(TrackTableModel.COL_STATUS, is_liked)
        # Automatically hide empty Album column when tracks have no album metadata
        has_any_album = any(bool(t.album) for t in tracks)
        self._table.setColumnHidden(
            TrackTableModel.COL_ALBUM,
            len(tracks) > 0 and not has_any_album,
        )

        # Toggle Liked-only membership filter chips vs editable sync-status chips
        self._filter_chips["unassigned"].setVisible(is_liked)
        self._filter_chips["assigned"].setVisible(is_liked)
        self._filter_chips["pending"].setVisible(not is_liked)
        self._filter_chips["failed"].setVisible(not is_liked)
        self._filter_chips["synced"].setVisible(not is_liked)
        unassigned_count = 0
        if is_liked:
            unassigned_count = sum(1 for t in tracks if not memberships.get(t.video_id))
            assigned_count = len(tracks) - unassigned_count
            self._filter_chips["unassigned"].setText(f"Без плейлиста ({unassigned_count})")
            self._filter_chips["assigned"].setText(f"У плейлистах ({assigned_count})")
            if any(
                self._filter_chips[k].isChecked() for k in ("pending", "failed", "synced")
            ):
                self._filter_chips["all"].setChecked(True)
                self._proxy_model.set_state_filter("all")
        elif (
            self._filter_chips["unassigned"].isChecked()
            or self._filter_chips["assigned"].isChecked()
        ):
            self._filter_chips["all"].setChecked(True)
            self._proxy_model.set_state_filter("all")

        # Ensure index column comfortably fits 4-5 digit track numbers (e.g. 1250, 10000)
        index_width = self._tokens.px(78 if len(tracks) >= 10000 else 64)
        self._table.setColumnWidth(TrackTableModel.COL_INDEX, index_width)

        self._playlist_title_lbl.setText(playlist.title)
        meta_parts = [f"{len(tracks)} треків у кеші"]
        if is_liked:
            meta_parts.append(f"без плейлиста: {unassigned_count}")
        if playlist.last_synced_at:
            synced_str = playlist.last_synced_at.astimezone().strftime("%H:%M:%S")
            meta_parts.append(f"оновлено {synced_str}")
        if not playlist.is_editable:
            meta_parts.append("лише читання / копіювання")
        if playlist.pending_count:
            meta_parts.append(f"{playlist.pending_count} очікує синхронізації")
        if playlist.failed_count:
            meta_parts.append(f"{playlist.failed_count} помилок")
        self._playlist_meta_lbl.setText(" · ".join(meta_parts))

        self._sort_btn.setEnabled(not self._busy and len(tracks) > 1)
        self._refresh_pl_btn.setEnabled(not self._busy and self._sync_service is not None)
        self._dedupe_btn.setEnabled(not self._busy and playlist.is_editable and len(tracks) > 1)
        self._ru_filter_btn.setEnabled(not self._busy and len(tracks) > 0)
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

        # If playlist tracks haven't been pulled yet, fetch them automatically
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

        self._selection_lbl.setText(f"Обрано треків: {count}")
        self._move_btn.setEnabled(editable and not self._busy)
        self._delete_btn.setEnabled(editable and not self._busy)
        self._copy_btn.setEnabled(not self._busy)

        # Show Undo button only if at least one selected track has a staged/failed local change
        has_local = False
        for rid in row_ids:
            tr = self._repo.get_track(rid)
            if tr and tr.sync_state in (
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

        menu = QMenu(self)

        first_track = self._repo.get_track(row_ids[0])
        if first_track is not None:
            act_play = QAction(f"Слухати «{first_track.title}» у вікні плеєра", self)
            act_play.triggered.connect(
                lambda _=False, t=first_track: self._open_track_in_player(t)
            )
            menu.addAction(act_play)

            act_open = QAction("Відкрити в зовнішньому браузері", self)
            act_open.triggered.connect(
                lambda _=False, t=first_track: self._open_track_in_external_browser(t)
            )
            menu.addAction(act_open)
            menu.addSeparator()

        act_move = QAction(f"Перемістити в інший плейлист ({len(row_ids)})…", self)
        act_move.setEnabled(editable and not self._busy)
        act_move.triggered.connect(lambda: self._on_transfer_selected("move"))
        menu.addAction(act_move)

        act_copy = QAction(f"Копіювати в плейлист ({len(row_ids)})…", self)
        act_copy.setEnabled(not self._busy)
        act_copy.triggered.connect(lambda: self._on_transfer_selected("copy"))
        menu.addAction(act_copy)

        menu.addSeparator()

        act_del = QAction(f"Видалити з плейлиста ({len(row_ids)})", self)
        act_del.setEnabled(editable and not self._busy)
        act_del.triggered.connect(self._on_delete_selected)
        menu.addAction(act_del)

        act_undo = QAction("Скасувати локальні зміни", self)
        act_undo.setEnabled(not self._busy)
        act_undo.triggered.connect(self._on_discard_selected)
        menu.addAction(act_undo)

        menu.exec(self._table.viewport().mapToGlobal(pos))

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
            QMessageBox.warning(self, "Дія недоступна", str(exc))
            return

        self._clear_selection()
        self._reload_ui_from_cache()
        self._status_bar.showMessage(
            f"Додано в чергу видалення: {len(ops)} тр. Натисніть «Синхронізувати» "
            "для застосування на сервері.",
            5000,
        )
        self._maybe_auto_sync()

    def _on_transfer_selected(self, mode: str) -> None:
        if not self._active_playlist_id or self._busy:
            return
        row_ids = self._selected_row_ids()
        if not row_ids:
            return

        playlists = self._playlist_service.list_playlists()
        dlg = TransferTracksDialog(
            tokens=self._tokens,
            playlists=playlists,
            source_playlist_id=self._active_playlist_id,
            track_count=len(row_ids),
            mode=mode,
            parent=self,
        )
        if dlg.exec() != TransferTracksDialog.DialogCode.Accepted or not dlg.selected_playlist_id:
            return

        try:
            if mode == "move":
                ops = self._playlist_service.stage_move_tracks(
                    self._active_playlist_id,
                    dlg.selected_playlist_id,
                    row_ids,
                )
                msg = f"Заплановано переміщення {len(ops)} тр."
            else:
                ops = self._playlist_service.stage_copy_tracks(
                    self._active_playlist_id,
                    dlg.selected_playlist_id,
                    row_ids,
                )
                msg = f"Заплановано копіювання {len(ops)} тр."
        except YtmManagerError as exc:
            QMessageBox.warning(self, "Дія недоступна", str(exc))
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
                "Дублікатів не знайдено",
                f"У плейлисті «{playlist.title}» усі треки унікальні.",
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
        dlg = RuFilterDialog(
            tokens=self._tokens,
            playlist_title=playlist.title,
            tracks=tracks,
            rules=rules,
            rules_path=self._settings.ru_rules_path,
            is_editable=playlist.is_editable,
            parent=self,
        )
        if dlg.exec() != RuFilterDialog.DialogCode.Accepted or not dlg.selected_row_ids:
            return

        if playlist.is_editable:
            ops = self._playlist_service.stage_remove_tracks(
                self._active_playlist_id,
                dlg.selected_row_ids,
            )
            self._reload_ui_from_cache()
            self._status_bar.showMessage(
                f"Додано в чергу видалення (Фільтр RU): {len(ops)} тр.",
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
    # Async Server Sync Actions (QThreadPool)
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
        )

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        self._sidebar.set_busy(busy)
        self._sync_panel.set_busy(busy)
        self._sort_btn.setEnabled(not busy and self._active_playlist_id is not None)
        self._refresh_pl_btn.setEnabled(not busy and self._sync_service is not None)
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
                self._playlist_title_lbl.setText("Завантаження плейлистів…")
                self._playlist_meta_lbl.setText("Отримуємо дані з сервера YouTube Music")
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
        self._status_bar.showMessage("Помилка операції", 5000)
        QMessageBox.critical(self, "Помилка синхронізації", error_msg)

    def _on_pull_all(self) -> None:
        if self._sync_service is None:
            self._open_auth_dialog()
            return
        self._run_background(
            self._sync_service.pull_all,
            self._after_pull_all,
            "Завантаження всіх плейлистів із сервера…",
            pass_progress=True,
        )

    def _after_pull_all(self, playlists: list[Playlist]) -> None:
        self._reload_ui_from_cache()
        self._status_bar.showMessage(
            f"Завантажено плейлистів: {len(playlists)}",
            5000,
        )

    def _on_open_sort_menu(self) -> None:
        if not self._active_playlist_id:
            return
        playlist = self._playlist_service.get_playlist(self._active_playlist_id)
        if playlist is None:
            return

        menu = QMenu(self)

        # Local instant view sorting (never alters server order)
        local_hdr = menu.addAction("Локальний перегляд (без змін на сервері)")
        local_hdr.setEnabled(False)

        act_pos_asc = QAction("Порядок у плейлисті (1 → N)", self)
        act_pos_asc.triggered.connect(
            lambda: self._table.sortByColumn(TrackTableModel.COL_INDEX, Qt.SortOrder.AscendingOrder)
        )
        menu.addAction(act_pos_asc)

        act_pos_desc = QAction("Зворотний порядок (N → 1)", self)
        act_pos_desc.triggered.connect(
            lambda: self._table.sortByColumn(
                TrackTableModel.COL_INDEX, Qt.SortOrder.DescendingOrder
            )
        )
        menu.addAction(act_pos_desc)

        act_title = QAction("Назва (А → Я)", self)
        act_title.triggered.connect(
            lambda: self._table.sortByColumn(TrackTableModel.COL_TITLE, Qt.SortOrder.AscendingOrder)
        )
        menu.addAction(act_title)

        act_artist = QAction("Виконавець (А → Я)", self)
        act_artist.triggered.connect(
            lambda: self._table.sortByColumn(
                TrackTableModel.COL_ARTIST, Qt.SortOrder.AscendingOrder
            )
        )
        menu.addAction(act_artist)

        menu.addSeparator()

        # Server-side native YouTube Music sorting (real date-added sort!)
        can_server_sort = bool(playlist.is_editable and self._sync_service is not None)
        srv_hdr = menu.addAction(
            "Сортування на сервері YouTube Music"
            if can_server_sort
            else "Серверне сортування (недоступно для «Сподобалося»)"
        )
        srv_hdr.setEnabled(False)

        server_options: tuple[tuple[str, PlaylistSortMode], ...] = (
            ("За датою додавання: спочатку новіші", PlaylistSortMode.NEWEST_FIRST),
            ("За датою додавання: спочатку старіші", PlaylistSortMode.NEWEST_LAST),
            ("За назвою (на сервері)", PlaylistSortMode.TITLE),
            ("За виконавцем (на сервері)", PlaylistSortMode.ARTIST),
            ("Ручний порядок (на сервері)", PlaylistSortMode.MANUAL),
        )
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
            "Застосування сортування на сервері YouTube Music…",
            pid,
            sort_mode,
        )

    def _after_server_sort(self, tracks: list[Any]) -> None:
        self._table.sortByColumn(TrackTableModel.COL_INDEX, Qt.SortOrder.AscendingOrder)
        self._reload_ui_from_cache()
        self._status_bar.showMessage(
            f"Сервер застосував новий порядок треків ({len(tracks)} тр.)",
            5000,
        )

    def _on_refresh_current_playlist(self) -> None:
        if self._sync_service is None or not self._active_playlist_id:
            return
        pid = self._active_playlist_id
        self._run_background(
            self._sync_service.pull_playlist,
            lambda tracks: (
                self._reload_ui_from_cache(),
                self._status_bar.showMessage(f"Плейлист оновлено ({len(tracks)} тр.)", 4000),
            ),
            "Оновлення плейлиста із сервера…",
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
            f"Створення плейлиста «{dlg.playlist_title}» на сервері…",
            dlg.playlist_title,
            dlg.playlist_description,
            dlg.playlist_privacy,
        )

    def _after_playlist_created(self, created: Playlist) -> None:
        self._active_playlist_id = created.playlist_id
        self._reload_ui_from_cache()
        self._status_bar.showMessage(f"Плейлист «{created.title}» створено на сервері", 5000)

    def _on_push_pending(self) -> None:
        if self._sync_service is None:
            self._open_auth_dialog()
            return
        summary = self._playlist_service.get_sync_summary()
        if summary.pending == 0:
            self._status_bar.showMessage("Усі локальні зміни вже синхронізовано", 3000)
            return

        self._run_background(
            self._sync_service.push_pending,
            self._after_push_pending,
            f"Відправка змін на сервер ({summary.pending})…",
            pass_progress=True,
        )

    def _after_push_pending(self, report: PushReport) -> None:
        self._reload_ui_from_cache()
        if report.failed == 0:
            self._status_bar.showMessage(
                f"Сервер підтвердив усі зміни: {report.accepted}/{report.total}",
                6000,
            )
        else:
            self._status_bar.showMessage(
                f"Прийнято сервером: {report.accepted}, помилок: {report.failed}. "
                "Перевірте панель синхронізації.",
                8000,
            )

    def closeEvent(self, event: Any) -> None:
        if self._web_player is not None:
            self._web_player.shutdown()
            self._web_player = None
        self._repo.close()
        super().closeEvent(event)
