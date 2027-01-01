"""Headless Qt smoke tests for design tokens, models, and MainWindow."""

from __future__ import annotations

import os

import pytest
from PySide6.QtWidgets import QApplication

from ytm_manager.config.settings import AppSettings, LanguageMode, ThemeMode
from ytm_manager.domain.models import TrackSyncState
from ytm_manager.infrastructure.storage.repository import PlaylistRepository
from ytm_manager.infrastructure.youtube.demo_provider import DemoMusicProvider
from ytm_manager.services.playlist_service import PlaylistService
from ytm_manager.services.sync_service import SyncService
from ytm_manager.ui.design.stylesheet import build_stylesheet
from ytm_manager.ui.design.tokens import get_tokens
from ytm_manager.ui.models.track_model import TrackFilterProxyModel, TrackTableModel
from ytm_manager.ui.widgets.main_window import MainWindow, build_youtube_music_url

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_design_tokens_scaling_and_stylesheet() -> None:
    light_1x = get_tokens(ThemeMode.LIGHT, 1.0)
    dark_15x = get_tokens(ThemeMode.DARK, 1.5)

    assert dark_15x.row_height > light_1x.row_height
    assert dark_15x.typography.body_large > light_1x.typography.body_large
    assert light_1x.colors.surface != dark_15x.colors.surface

    qss_light = build_stylesheet(light_1x)
    qss_dark = build_stylesheet(dark_15x)
    assert "#1A73E8" in qss_light
    assert "#8AB4F8" in qss_dark


def test_track_model_and_filter_proxy(qapp: QApplication) -> None:
    repo = PlaylistRepository(":memory:")
    provider = DemoMusicProvider(latency_sec=0.0)
    sync_svc = SyncService(repo, provider)
    pl_svc = PlaylistService(repo)
    sync_svc.pull_all()

    tracks = pl_svc.list_tracks("PL_FOCUS_DEEP")
    pl_svc.stage_remove_tracks("PL_FOCUS_DEEP", [tracks[0].row_id])

    tokens = get_tokens(ThemeMode.LIGHT, 1.0)
    model = TrackTableModel(tokens)
    model.set_tracks(pl_svc.list_tracks("PL_FOCUS_DEEP"))

    proxy = TrackFilterProxyModel()
    proxy.setSourceModel(model)

    assert proxy.rowCount() == len(tracks)

    proxy.set_state_filter("pending")
    assert proxy.rowCount() == 1

    proxy.set_state_filter("all")
    proxy.set_search_query("Tycho")
    assert proxy.rowCount() == 3  # A Walk (x2) + Awake
    repo.close()


def test_main_window_initializes_and_switches_theme_and_scale(
    qapp: QApplication,
    tmp_path,
) -> None:
    repo = PlaylistRepository(tmp_path / "ui_test.db")
    provider = DemoMusicProvider(latency_sec=0.0)
    SyncService(repo, provider).pull_all()

    settings = AppSettings(theme=ThemeMode.LIGHT, ui_scale=1.0, demo_mode=True)
    window = MainWindow(settings=settings, repository=repo, provider=provider)
    window.show()
    qapp.processEvents()

    assert window._track_model.rowCount() > 0

    # Switch theme and HiDPI scale dynamically
    window._apply_design_tokens(get_tokens(ThemeMode.DARK, 1.25))
    qapp.processEvents()
    assert window._tokens.theme == ThemeMode.DARK
    assert window._tokens.scale == 1.25
    assert window._table.verticalHeader().defaultSectionSize() == window._tokens.row_height

    # Verify a track can be staged and reflects in sync panel
    first_track = window._track_model.track_at(0)
    assert first_track is not None
    assert first_track.sync_state == TrackSyncState.SYNCED
    window.close()


def test_loading_card_replaces_onboarding_during_initial_sync(
    qapp: QApplication,
    tmp_path,
) -> None:
    repo = PlaylistRepository(tmp_path / "empty_loading.db")
    settings = AppSettings(theme=ThemeMode.LIGHT, ui_scale=1.0, demo_mode=False)
    window = MainWindow(settings=settings, repository=repo, provider=None)
    window.show()
    qapp.processEvents()

    assert window._empty_card.isVisible()
    assert not window._loading_card.isVisible()

    # Simulate initial library download in progress on empty cache
    window._set_busy(True, "Завантаження «Улюблене» (1/10)…")
    qapp.processEvents()

    assert not window._empty_card.isVisible()
    assert window._loading_card.isVisible()
    assert window._loading_step_lbl.text() == "Завантаження «Улюблене» (1/10)…"

    window._on_worker_progress(3, 10, "Завантаження «Рок» (3/10)…")
    qapp.processEvents()
    assert window._loading_progress_bar.value() == 3
    assert window._loading_progress_bar.maximum() == 10
    window.close()


def test_liked_playlist_shows_unassigned_column_and_filter_chip(
    qapp: QApplication,
    tmp_path,
) -> None:
    repo = PlaylistRepository(tmp_path / "liked_ui.db")
    provider = DemoMusicProvider(latency_sec=0.0)
    SyncService(repo, provider).pull_all()

    settings = AppSettings(
        theme=ThemeMode.LIGHT,
        ui_scale=1.0,
        demo_mode=True,
        last_playlist_id="LM",
    )
    window = MainWindow(settings=settings, repository=repo, provider=provider)
    window.show()
    qapp.processEvents()

    assert not window._table.isColumnHidden(TrackTableModel.COL_PLAYLISTS)
    assert window._filter_chips["unassigned"].isVisible()
    assert "(4)" in window._filter_chips["unassigned"].text()

    # Clicking the "unassigned" filter chip shows only the 4 Liked tracks not in any playlist
    window._filter_chips["unassigned"].click()
    qapp.processEvents()
    assert window._proxy_model.rowCount() == 4

    # Switching to a regular playlist hides the Liked-only column and resets filter
    window._on_playlist_selected("PL_FOCUS_DEEP")
    qapp.processEvents()
    assert window._table.isColumnHidden(TrackTableModel.COL_PLAYLISTS)
    assert not window._filter_chips["unassigned"].isVisible()
    assert window._filter_chips["all"].isChecked()

    # Verify official YouTube Music browser URL builder and cookie header parser
    from ytm_manager.ui.widgets.web_player_window import parse_cookie_header

    assert (
        build_youtube_music_url("abc123", "PL_REAL")
        == "https://music.youtube.com/watch?v=abc123&list=PL_REAL"
    )
    assert parse_cookie_header("SID=111; __Secure-3PSID=abc=def; ") == [
        ("SID", "111"),
        ("__Secure-3PSID", "abc=def"),
    ]

    # Verify live UK -> EN language toggle updates headers and buttons
    window._on_toggle_language()
    qapp.processEvents()
    assert window._sort_btn.text() == "Sort"
    assert window._tools_btn.text() == "Tools"
    window._on_toggle_language()
    qapp.processEvents()
    assert window._sort_btn.text() == "Сортування"

    # Verify window state persists cleanly on close
    window.resize(1300, 820)
    window.close()
    assert window._settings.window_width >= 1140
    assert window._settings.window_height >= 680


def test_ru_filter_dialog_whitelist_button_removes_and_persists(
    qapp: QApplication,
    tmp_path,
) -> None:
    from ytm_manager.domain.models import PlaylistTrack
    from ytm_manager.domain.ru_filter import load_ru_rules
    from ytm_manager.ui.dialogs.ru_filter_dialog import RuFilterDialog

    rules_path = tmp_path / "ru_rules.json"
    tracks = [
        PlaylistTrack(
            row_id="pl::sv::0",
            playlist_id="pl",
            video_id="vid_collab_1",
            title="Мы вместе",
            artists="Collab A, Collab B",
            position=0,
        ),
    ]
    tokens = get_tokens(ThemeMode.LIGHT, 1.0)
    dlg = RuFilterDialog(
        tokens=tokens,
        playlist_title="Test",
        tracks=tracks,
        rules=load_ru_rules(rules_path),
        rules_path=rules_path,
    )
    assert dlg._list.count() == 1
    assert dlg._whitelist_btn.isEnabled()

    # Clicking "Not RU" immediately removes the row and persists to disk
    dlg._whitelist_btn.click()
    qapp.processEvents()
    assert dlg._list.count() == 0
    assert rules_path.exists()

    # Reopening the dialog with saved rules keeps the track hidden
    dlg2 = RuFilterDialog(
        tokens=tokens,
        playlist_title="Test",
        tracks=tracks,
        rules=load_ru_rules(rules_path),
        rules_path=rules_path,
    )
    assert dlg2._list.count() == 0
    dlg.close()
    dlg2.close()


def test_sidebar_refresh_button_fits_and_splitters_resize_independently(
    qapp: QApplication,
    repo: PlaylistRepository,
) -> None:
    provider = DemoMusicProvider(latency_sec=0.0)
    SyncService(repo, provider).pull_all()

    settings = AppSettings(
        demo_mode=True,
        theme=ThemeMode.DARK,
        language=LanguageMode.UK,
        last_playlist_id="LM",
    )
    window = MainWindow(settings=settings, repository=repo, provider=provider)
    window.resize(1440, 880)
    window.show()
    qapp.processEvents()

    # "Оновити все" must never be clipped below its sizeHint
    pull_btn = window._sidebar._pull_all_btn
    assert pull_btn.width() >= pull_btn.sizeHint().width()

    # Window minimumSizeHint must fit comfortably inside a 1440px display
    assert window.minimumSizeHint().width() <= 1280

    # Widening the right drawer must NOT shrink the left sidebar or force-resize the window
    s0 = window._splitter.sizes()
    window._splitter.setSizes([s0[0], s0[1] - 100, s0[2] + 100])
    qapp.processEvents()
    s1 = window._splitter.sizes()
    assert s1[0] == s0[0]
    assert s1[2] == s0[2] + 100
    assert window.width() == 1440

    # Widening the left sidebar must NOT shrink the right drawer or force-resize the window
    window._splitter.setSizes([s1[0] + 70, s1[1] - 70, s1[2]])
    qapp.processEvents()
    s2 = window._splitter.sizes()
    assert s2[0] == s1[0] + 70
    assert s2[2] == s1[2]
    assert window.width() == 1440
    window.close()


def test_checkboxes_have_checkmark_svg_and_toggle_on_first_click(qapp: QApplication) -> None:
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QListWidgetItem

    from ytm_manager.ui.design.icons import checkmark_svg_url
    from ytm_manager.ui.widgets.checkable_list import CheckableListWidget

    # QSS must render a real SVG checkmark on checked QCheckBox indicators (not a blank fill)
    tokens = get_tokens(ThemeMode.DARK, 1.0)
    svg_path = checkmark_svg_url(tokens.colors.on_primary)
    qss = build_stylesheet(tokens)
    assert f'image: url("{svg_path}")' in qss

    # CheckableListWidget must toggle reliably on the very first click inside the checkbox zone
    lst = CheckableListWidget(tokens, toggle_on_row_click=False)
    lst.resize(500, 200)
    item = QListWidgetItem("Sample track")
    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
    item.setCheckState(Qt.CheckState.Checked)
    lst.addItem(item)
    lst.show()
    qapp.processEvents()

    rect = lst.visualItemRect(item)
    cb_center = QPointF(rect.left() + 20, rect.center().y())
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        cb_center,
        cb_center,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    lst.mousePressEvent(press)
    assert item.checkState() == Qt.CheckState.Unchecked

    # Second single click toggles right back to Checked
    lst.mousePressEvent(press)
    assert item.checkState() == Qt.CheckState.Checked
    lst.close()


def test_toast_overlay_chevron_and_thumbnail_toggle(
    qapp: QApplication,
    repo: PlaylistRepository,
) -> None:
    from ytm_manager.ui.design.icons import chevron_down_svg_url

    provider = DemoMusicProvider(latency_sec=0.0)
    SyncService(repo, provider).pull_all()

    settings = AppSettings(
        demo_mode=True,
        theme=ThemeMode.LIGHT,
        language=LanguageMode.UK,
        last_playlist_id="PL_FOCUS_DEEP",
    )
    window = MainWindow(settings=settings, repository=repo, provider=provider)
    window.resize(1440, 880)
    window.show()
    qapp.processEvents()

    # No legacy QStatusBar; floating ToastOverlay stays hidden when idle
    assert not window._status_bar.isVisible()
    window._status_bar.showMessage("Сервер підтвердив 3 зміни", 3000)
    assert window._status_bar.isVisible()
    assert window._status_bar.current_text() == "Сервер підтвердив 3 зміни"
    window._status_bar.clear()
    assert not window._status_bar.isVisible()

    # QComboBox dropdown chevron SVG is wired in QSS
    qss = build_stylesheet(window._tokens)
    chevron_path = chevron_down_svg_url(window._tokens.colors.on_surface_variant)
    assert f'image: url("{chevron_path}")' in qss

    # Thumbnail toggle persists cleanly
    assert window._settings.show_thumbnails is True
    window._on_toggle_thumbnails(False)
    assert window._settings.show_thumbnails is False
    window._on_toggle_thumbnails(True)
    assert window._settings.show_thumbnails is True
    window.close()


def test_new_dialogs_catalog_stats_import_and_ru_rules_tab(
    qapp: QApplication,
    repo: PlaylistRepository,
    tmp_path,
) -> None:
    from ytm_manager.domain.models import PlaylistTrack
    from ytm_manager.domain.ru_filter import load_ru_rules
    from ytm_manager.services.export_service import export_playlist_json
    from ytm_manager.ui.dialogs.catalog_search_dialog import CatalogSearchDialog
    from ytm_manager.ui.dialogs.import_dialog import ImportBackupDialog
    from ytm_manager.ui.dialogs.ru_filter_dialog import RuFilterDialog
    from ytm_manager.ui.dialogs.stats_dialog import StatisticsDialog

    provider = DemoMusicProvider(latency_sec=0.0)
    pl_svc = PlaylistService(repo)
    SyncService(repo, provider).pull_all()
    tokens = get_tokens(ThemeMode.DARK, 1.0)

    # 1. Catalog search dialog populates results from provider
    cat_dlg = CatalogSearchDialog(tokens, provider, pl_svc.list_playlists(), "PL_DRIVE_NIGHT")
    hits = provider.search_catalog("Muse")
    assert len(hits) >= 1
    cat_dlg._on_search_finished(hits)
    assert cat_dlg._table.rowCount() == len(hits)
    cat_dlg.close()

    # 2. Statistics dialog renders playlist & library tabs cleanly
    st_dlg = StatisticsDialog(
        tokens,
        pl_svc.compute_playlist_stats("PL_FOCUS_DEEP"),
        pl_svc.compute_library_stats(),
    )
    assert st_dlg.isEnabled()
    st_dlg.close()

    # 3. Import backup dialog loads exported JSON and enables import button
    pl = pl_svc.get_playlist("PL_DRIVE_NIGHT")
    assert pl is not None
    backup_file = tmp_path / "backup.json"
    export_playlist_json(pl, pl_svc.list_tracks("PL_DRIVE_NIGHT"), backup_file)
    imp_dlg = ImportBackupDialog(tokens, pl_svc.list_playlists(), "PL_FOCUS_DEEP")
    assert imp_dlg.load_file(backup_file) is True
    assert imp_dlg._list.count() == 1
    assert imp_dlg._confirm_btn.isEnabled()
    imp_dlg.close()

    # 4. RU filter dialog Rules tab lists whitelisted artists & allows removing them live
    rules_path = tmp_path / "rules_tab.json"
    tracks = [
        PlaylistTrack(
            row_id="r1",
            playlist_id="pl",
            video_id="v1",
            title="Мы вместе",
            artists="Keep Band",
            position=0,
        )
    ]
    ru_dlg = RuFilterDialog(
        tokens=tokens,
        playlist_title="Test",
        tracks=tracks,
        rules=load_ru_rules(rules_path),
        rules_path=rules_path,
    )
    ru_dlg._whitelist_btn.click()
    qapp.processEvents()
    assert ru_dlg._list.count() == 0
    assert ru_dlg._allowed_artists_list.count() == 1
    assert ru_dlg._allowed_tracks_list.count() == 1

    # Remove artist and track rules via Rules tab -> track reappears in scanner
    ru_dlg._allowed_artists_list.item(0).setSelected(True)
    ru_dlg._on_remove_allowed_artists()
    ru_dlg._allowed_tracks_list.item(0).setSelected(True)
    ru_dlg._on_remove_allowed_tracks()
    assert ru_dlg._list.count() == 1
    ru_dlg.close()


def test_floating_selection_bar_causes_zero_table_shift(
    qapp: QApplication,
    repo: PlaylistRepository,
) -> None:
    provider = DemoMusicProvider(latency_sec=0.0)
    SyncService(repo, provider).pull_all()
    settings = AppSettings(
        demo_mode=True,
        theme=ThemeMode.DARK,
        language=LanguageMode.UK,
        last_playlist_id="PL_FOCUS_DEEP",
    )
    window = MainWindow(settings=settings, repository=repo, provider=provider)
    window.resize(1440, 880)
    window.show()
    qapp.processEvents()

    top_before = window._table.geometry().top()
    assert not window._selection_bar.isVisible()

    # Selecting a row shows the floating bar WITHOUT shifting the table down
    window._table.selectRow(0)
    qapp.processEvents()
    assert window._selection_bar.isVisible()
    assert window._table.geometry().top() == top_before

    # When both floating selection bar and toast are visible, toast sits cleanly above bar
    window._status_bar.showMessage("Test toast", 3000)
    qapp.processEvents()
    assert window._status_bar.geometry().bottom() < window._selection_bar.geometry().top()

    window._clear_selection()
    qapp.processEvents()
    assert not window._selection_bar.isVisible()

    # Docked in-app official player starts hidden and expands/collapses cleanly
    assert not window._web_player.isVisible()
    window._web_player.show()
    window._web_player.visibility_changed.emit(True)
    window._table.selectRow(0)
    qapp.processEvents()
    assert window._selection_bar.geometry().bottom() <= window._web_player.geometry().top()
    window._web_player.stop_and_hide()
    qapp.processEvents()
    assert not window._web_player.isVisible()

    # Verify open_track accepts both positional and keyword url forms (used by search dialogs)
    loaded_urls: list[str] = []

    class _FakeView:
        def setUrl(self, qurl) -> None:  # noqa: N802
            loaded_urls.append(qurl.toString())

    window._web_player._view = _FakeView()
    window._web_player._ensure_engine = lambda: None
    window._web_player.open_track(
        url="https://music.youtube.com/watch?v=abc12345678",
        title="Starlight",
        artists="Muse",
    )
    assert loaded_urls[-1] == "https://music.youtube.com/watch?v=abc12345678"
    assert window._web_player.isVisible()
    window._web_player._view = None
    window.close()
