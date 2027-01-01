"""Lightweight bilingual (UK / EN) UI translation registry."""

# ruff: noqa: E501

from __future__ import annotations

from ytm_manager.config.settings import LanguageMode

_CURRENT_LANG: LanguageMode = LanguageMode.UK

_TRANSLATIONS: dict[str, dict[str, str]] = {
    # General / common
    "ready": {"uk": "Готово", "en": "Ready"},
    "cancel": {"uk": "Скасувати", "en": "Cancel"},
    "close": {"uk": "Закрити", "en": "Close"},
    "save": {"uk": "Зберегти", "en": "Save"},
    "delete": {"uk": "Видалити", "en": "Delete"},
    "create": {"uk": "Створити", "en": "Create"},
    "refresh": {"uk": "Оновити", "en": "Refresh"},
    "connect": {"uk": "Підключити", "en": "Connect"},
    "connect_ytm": {"uk": "Підключити YouTube Music", "en": "Connect YouTube Music"},
    "open_demo": {"uk": "Відкрити Demo-режим", "en": "Open Demo Mode"},
    # Sidebar
    "not_connected": {"uk": "Не підключено", "en": "Not connected"},
    "refresh_all": {"uk": "Оновити все", "en": "Refresh all"},
    "refresh_all_tip": {
        "uk": "Викачати всі плейлисти та треки з YouTube Music",
        "en": "Download all playlists and tracks from YouTube Music",
    },
    "new_playlist_tip": {"uk": "Створити новий плейлист", "en": "Create a new playlist"},
    "global_search": {"uk": "Пошук по всіх", "en": "Search library"},
    "global_search_tip": {
        "uk": "Глобальний пошук треків по всіх плейлистах (Ctrl+Shift+F)",
        "en": "Search tracks across all playlists (Ctrl+Shift+F)",
    },
    "export_library": {"uk": "Бекап бібліотеки…", "en": "Backup library…"},
    "filter_playlists": {"uk": "Фільтр плейлистів…", "en": "Filter playlists…"},
    "playlists_caption": {"uk": "ПЛЕЙЛИСТИ ({count})", "en": "PLAYLISTS ({count})"},
    "tracks_count": {"uk": "{count} треків", "en": "{count} tracks"},
    "liked_badge": {"uk": "лайки", "en": "liked"},
    "pending_short": {"uk": "{count} очік.", "en": "{count} pend."},
    "failed_short": {"uk": "{count} пом.", "en": "{count} err."},
    "scale_label": {"uk": "Масштаб:", "en": "Scale:"},
    "account_tip": {
        "uk": "Налаштування акаунта / підключення",
        "en": "Account & connection settings",
    },
    "theme_tip": {
        "uk": "Перемкнути світлу / темну тему",
        "en": "Toggle Light / Dark theme",
    },
    "lang_tip": {"uk": "Мова інтерфейсу (UK / EN)", "en": "Interface language (UK / EN)"},
    # Sidebar playlist context menu
    "ctx_edit_playlist": {"uk": "Редагувати плейлист…", "en": "Edit playlist…"},
    "ctx_export_playlist": {"uk": "Експортувати плейлист…", "en": "Export playlist…"},
    "ctx_delete_playlist": {"uk": "Видалити плейлист…", "en": "Delete playlist…"},
    # Demo banner
    "demo_banner": {
        "uk": "Demo-режим (локальна симуляція сервера) — безпечно тестуйте масові дії та синхронізацію.",
        "en": "Demo mode (local server simulation) — safely test bulk edits and synchronization.",
    },
    # Header actions
    "select_playlist": {"uk": "Оберіть плейлист", "en": "Select a playlist"},
    "no_playlists_loaded": {
        "uk": "Немає завантажених плейлистів",
        "en": "No playlists loaded",
    },
    "loading_playlists": {"uk": "Завантаження плейлистів…", "en": "Loading playlists…"},
    "fetching_server": {
        "uk": "Отримуємо дані з сервера YouTube Music",
        "en": "Fetching data from YouTube Music server",
    },
    "sort_btn": {"uk": "Сортування", "en": "Sort"},
    "tools_btn": {"uk": "Інструменти", "en": "Tools"},
    "dupes_btn": {"uk": "Дублікати", "en": "Duplicates"},
    "ru_filter_btn": {"uk": "Фільтр RU", "en": "RU Filter"},
    "artists_menu": {"uk": "Виконавці плейлиста…", "en": "Top artists in playlist…"},
    "unavailable_menu": {"uk": "Недоступні треки…", "en": "Unavailable tracks…"},
    "export_pl_menu": {"uk": "Експортувати плейлист (CSV / JSON)…", "en": "Export playlist (CSV / JSON)…"},
    "export_all_menu": {"uk": "Бекап усієї бібліотеки (CSV / JSON)…", "en": "Backup full library (CSV / JSON)…"},
    "edit_pl_menu": {"uk": "Редагувати назву / опис плейлиста…", "en": "Edit playlist metadata…"},
    "delete_pl_menu": {"uk": "Видалити цей плейлист…", "en": "Delete this playlist…"},
    "drawer_tip": {
        "uk": "Показати / приховати панель синхронізації",
        "en": "Show / hide Sync Activity drawer",
    },
    # Search & Filter chips
    "search_tracks": {
        "uk": "Пошук треків за назвою, виконавцем або альбомом… (Ctrl+F)",
        "en": "Search tracks by title, artist, or album… (Ctrl+F)",
    },
    "chip_all": {"uk": "Усі", "en": "All"},
    "chip_unassigned": {"uk": "Без плейлиста ({count})", "en": "Unassigned ({count})"},
    "chip_assigned": {"uk": "У плейлистах ({count})", "en": "In playlists ({count})"},
    "chip_unavailable": {"uk": "Недоступні ({count})", "en": "Unavailable ({count})"},
    "chip_pending": {"uk": "Очікують", "en": "Pending"},
    "chip_failed": {"uk": "Помилки", "en": "Failed"},
    "chip_synced": {"uk": "Синхр.", "en": "Synced"},
    # Selection bar
    "selected_count": {"uk": "Обрано треків: {count}", "en": "Selected: {count}"},
    "listen_btn": {"uk": "Слухати", "en": "Play"},
    "move_btn": {"uk": "Перемістити…", "en": "Move…"},
    "copy_btn": {"uk": "Копіювати…", "en": "Copy…"},
    "unlike_btn": {"uk": "Зняти лайк", "en": "Unlike"},
    "undo_changes_btn": {"uk": "Скасувати зміни", "en": "Undo local"},
    "clear_selection_tip": {"uk": "Зняти виділення", "en": "Clear selection"},
    # Table columns & statuses
    "col_index": {"uk": "#", "en": "#"},
    "col_title": {"uk": "Назва", "en": "Title"},
    "col_artist": {"uk": "Виконавець", "en": "Artist"},
    "col_album": {"uk": "Альбом", "en": "Album"},
    "col_playlists": {"uk": "Плейлисти", "en": "Playlists"},
    "col_duration": {"uk": "Час", "en": "Time"},
    "col_status": {"uk": "Статус", "en": "Status"},
    "st_synced": {"uk": "Синхр.", "en": "Synced"},
    "st_pending_add": {"uk": "Додавання", "en": "Pending add"},
    "st_pending_remove": {"uk": "Видалення", "en": "Pending remove"},
    "st_syncing": {"uk": "Синхр…", "en": "Syncing…"},
    "st_failed": {"uk": "Помилка", "en": "Failed"},
    "no_playlist_badge": {"uk": "Без плейлиста", "en": "No playlist"},
    # Sync Panel
    "sync_title": {"uk": "Статус синхронізації", "en": "Sync status"},
    "pill_pending": {"uk": "Очікує: {count}", "en": "Pending: {count}"},
    "pill_accepted": {"uk": "Прийнято: {count}", "en": "Accepted: {count}"},
    "pill_failed": {"uk": "Помилок: {count}", "en": "Failed: {count}"},
    "sync_now_btn": {"uk": "Синхронізувати зміни ({count})", "en": "Sync changes ({count})"},
    "all_synced_btn": {"uk": "Усе синхронізовано", "en": "All synced"},
    "auto_sync_cb": {"uk": "Автосинхронізація на сервер", "en": "Auto-sync to server"},
    "tab_queue": {"uk": "Черга ({count})", "en": "Queue ({count})"},
    "tab_confirmed": {"uk": "Підтверджено ({count})", "en": "Confirmed ({count})"},
    "retry_errors_btn": {"uk": "Повторити помилки", "en": "Retry failed"},
    "discard_queue_btn": {"uk": "Скасувати чергу", "en": "Discard queue"},
    "clear_history_btn": {"uk": "Очистити журнал", "en": "Clear history"},
    "retry_btn": {"uk": "Повторити", "en": "Retry"},
    "queue_empty": {
        "uk": "Немає локальних змін у черзі.\nВидаляйте або переміщайте треки — вони з'являться тут до відправки на сервер.",
        "en": "No pending local changes.\nRemove, unlike, or move tracks — they will appear here before syncing.",
    },
    "history_empty": {
        "uk": "Поки немає підтверджених змін за цю сесію.\nПісля синхронізації тут відображатиметься точний час прийняття сервером.",
        "en": "No server-confirmed operations yet.\nOnce synced, exact server acceptance timestamps appear here.",
    },
    # Operation types
    "op_remove": {"uk": "Видалення", "en": "Remove"},
    "op_unlike": {"uk": "Зняття лайку", "en": "Unlike"},
    "op_add": {"uk": "Копіювання / Додавання", "en": "Copy / Add"},
    "op_move": {"uk": "Переміщення", "en": "Move"},
    "op_create_pl": {"uk": "Новий плейлист", "en": "Create playlist"},
    "op_edit_pl": {"uk": "Редагування плейлиста", "en": "Edit playlist"},
    "op_delete_pl": {"uk": "Видалення плейлиста", "en": "Delete playlist"},
    "op_sort_pl": {"uk": "Сортування плейлиста", "en": "Sort playlist"},
    # Empty & Loading states
    "welcome_title": {
        "uk": "Ласкаво просимо до YTM Playlist Studio",
        "en": "Welcome to YTM Playlist Studio",
    },
    "welcome_desc": {
        "uk": "Керуйте плейлистами YouTube Music на великому екрані: масово видаляйте треки, переносьте їх між плейлистами, прибирайте дублікати та завжди бачте, які локальні зміни вже прийнято сервером.",
        "en": "Manage YouTube Music playlists on desktop: bulk-delete or move tracks, deduplicate, filter unavailable songs, and track every server-confirmed change.",
    },
    "loading_title": {"uk": "Завантаження бібліотеки…", "en": "Loading library…"},
    "loading_hint": {
        "uk": "Плейлисти й треки зберігаються в локальному SQLite-кеші — наступні запуски відкриватимуться миттєво.",
        "en": "Playlists and tracks are cached in local SQLite — future launches open instantly.",
    },
    # Session expired prompt
    "session_expired_title": {
        "uk": "Сесія YouTube Music застаріла",
        "en": "YouTube Music session expired",
    },
    "session_expired_body": {
        "uk": "Сервер відхилив запит (cookies або токен авторизації застаріли).\n\nОновити підключення зараз?",
        "en": "The server rejected the request because your cookies or session expired.\n\nWould you like to reconnect now?",
    },
}


def set_language(lang: LanguageMode | str) -> None:
    """Set the active application language."""
    global _CURRENT_LANG
    _CURRENT_LANG = LanguageMode(lang) if isinstance(lang, str) else lang


def get_language() -> LanguageMode:
    """Return the active application language."""
    return _CURRENT_LANG


def tr(key: str, **kwargs: object) -> str:
    """Translate a key into the active language with optional format arguments."""
    entry = _TRANSLATIONS.get(key)
    if entry is None:
        return key
    text = entry.get(_CURRENT_LANG.value) or entry.get("uk") or key
    return text.format(**kwargs) if kwargs else text
