# YTM Playlist Studio

Cross-platform desktop playlist manager for **YouTube Music** built with **Python + PySide6 (Qt 6)**, a local SQLite cache, a transactional sync outbox, and transparent per-track server acceptance tracking.

The interface follows [DESIGN.md](DESIGN.md) (Google Material Design 3 principles, quiet-by-default data tables, and full High-DPI / 4K scaling support).

---

## Features

- **Full library sync**: Downloads all playlists and complete track lists (without the default 100-track truncation) into a local SQLite WAL database.
- **Bulk playlist operations**:
  - Bulk remove, copy, and idempotent two-phase move between playlists with **live duplicate-skip preview** (`Skip tracks already in destination playlist`).
  - **Direct Unlike in Liked Songs (`LM`)**: stage and batch-apply unlikes (`rate_song(..., INDIFFERENT)`) straight from the sync queue.
  - One-click duplicate detection and **Unavailable tracks** cleanup (`is_available` filter + review dialog).
  - **Global Library Search (`Ctrl+Shift+F`) & Online Catalog Search (`Ctrl+K`)**: search across all cached playlists or search YouTube Music online (`yt.search`) to preview and stage new tracks directly into any editable playlist.
  - **Statistics & Top Artists**: inspect total playlist/library duration, unique artists, Top-10 artists, and playlist breakdown, or select all tracks by an artist in one click.
  - **Playlist management, Export & Backup Import/Restore**: edit playlist title/description/privacy, delete playlists, export single playlists or the full library to **CSV** / **JSON**, and import/restore JSON or CSV backups into existing or newly created playlists.
  - **Russian music filter & Rules Editor**: two-tier transparent scanner (high/medium confidence with explicit match reasons) plus a dedicated **My Rules** tab to inspect, add, and remove allowlist/blocklist artists and tracks (`ru_filter_rules.json`).
  - **Liked Songs (`LM`) coverage tracker**: highlights liked tracks not yet added to any other playlist, with quick filters and live updates.
  - **Sorting**: instant local view sorting as well as native YouTube Music server-side sorting by date added (`NEWEST_FIRST` / `NEWEST_LAST`), title, or artist.
- **Transparent server sync & session health**:
  - Synced tracks render quietly in the table while staged additions, removals, unlikes, in-flight requests, and failures stand out with semantic status badges.
  - Right-hand **Sync Activity** drawer separates the **Pending Queue** (with per-item *Retry* / *Discard* actions) from **Confirmed History** (with exact server acceptance timestamps).
  - Detects expired YouTube Music cookies (`HTTP 401/403` / `SessionExpiredError`) and prompts immediately to reconnect.
- **Docked in-app official web player**: Double-clicking a track in any playlist or online catalog search opens the official `music.youtube.com` web player docked inside the main window (Play/Pause, Compact/Expand, Open in browser, Stop/Hide)—100% official YouTube Music playback with zero stream scraping.
- **High-DPI, i18n & persistent layout**: Logical `pt` typography, native `devicePixelRatio` vector SVG icons, runtime UI scale selector (`100%`–`150%`), live **UK / EN** language toggle, Light/Dark Material 3 themes, and persisted window size, splitter, and column widths.

---

## Quick Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pip install -e .

# Launch the application
python run.py

# Or launch directly in isolated Demo Sandbox mode (no YouTube Music account required)
python run.py --demo
```

---

## Connecting Your YouTube Music Account

Credentials are stored locally at `~/.config/ytm_playlist_studio/browser.json` with `0600` permissions (never committed to Git). The connection dialog supports three methods:

1. **Copy as fetch (Node.js) / Copy as cURL (bash) / Request Headers** *(recommended)*:
   - Open `music.youtube.com` in Chrome or Firefox while signed in.
   - Press `F12` → **Network** → filter by `browse`.
   - Click **Library** (or any playlist) inside YouTube Music so a `POST browse` request appears.
   - Right-click the `browse` request → **Copy → Copy as fetch (Node.js)** (or **Copy as cURL (bash)** in Chrome, or **Copy Request Headers** in Firefox) and paste it into the dialog.
2. **Embedded sign-in tab**: Sign into `music.youtube.com` directly inside the dialog's embedded browser tab; YouTube session cookies are captured automatically. *(Note: Google may occasionally block embedded WebView logins depending on account security settings—use Method 1 if that occurs.)*
3. **Existing auth file**: Select an existing `browser.json` or `oauth.json` created by `ytmusicapi`.

---

## Architecture

```text
src/ytm_manager/
├── app.py                          # Bootstrap: HiDPI policy, LD_LIBRARY_PATH isolation, logging, DI
├── config/
│   └── settings.py                 # XDG paths and persisted user preferences
├── domain/
│   ├── models.py                   # Pure dataclasses and enums (zero UI dependencies)
│   ├── exceptions.py               # Typed domain exception hierarchy
│   └── ru_filter.py                # Customizable Russian-language/origin track detector
├── i18n/
│   ├── loader.py                   # Cached locale catalog loader & tr() lookup with fallback
│   └── locales/
│       ├── en.json                 # English UI translation catalog
│       └── uk.json                 # Ukrainian UI translation catalog
├── infrastructure/
│   ├── logging_setup.py            # Rotating file + console logging
│   ├── storage/repository.py       # Thread-safe SQLite WAL repository & sync outbox
│   └── youtube/
│       ├── protocol.py             # MusicProvider protocol for DI & testing
│       ├── auth.py                 # Fetch/cURL/raw header & cookie parser -> browser.json
│       ├── client.py               # Live ytmusicapi adapter
│       └── demo_provider.py        # Isolated in-memory sandbox server for Demo mode
├── services/
│   ├── export_service.py           # CSV (UTF-8 BOM) & JSON playlist/library exporter
│   ├── playlist_service.py         # Local staging mutations, deduplication, undo/discard
│   └── sync_service.py             # Pull reconciliation, batched push, server-side sorting
└── ui/
    ├── design/                     # Material 3 tokens, QSS generator, HiDPI SVG icons
    ├── models/                     # TrackTableModel & TrackFilterProxyModel
    ├── delegates/                  # Quiet-by-default sync status & playlist membership delegates
    ├── dialogs/                    # Auth, Transfer, NewPlaylist, Duplicates, RU Filter, Search, Artists, Unavailable
    ├── widgets/                    # MainWindow, Sidebar, SyncActivityPanel, YouTubeMusicWebWindow
    └── workers.py                  # Main-thread-safe BackgroundTaskManager for QThreadPool
```

---

## Testing & Linting

```bash
# Run unit, integration, and headless Qt smoke tests
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v

# Run ruff linter
.venv/bin/ruff check src tests run.py
```

---

## Building & Releases (Linux AppImage & Windows EXE)

GitHub Actions automatically builds both **Linux `x86_64` AppImage** and **Windows `x64` standalone `.exe`** binaries:

- **Automatic release on tag push**:
  ```bash
  git tag v0.2.0
  git push origin v0.2.0
  ```
  Triggers [release.yml](.github/workflows/release.yml), runs `ruff` + `pytest`, builds both binaries, generates `SHA256SUMS.txt`, and publishes a GitHub Release automatically.
- **Manual build**: Open **Actions → Build & Release (AppImage + Windows EXE) → Run workflow** to build downloadable artifacts (and optionally create a GitHub Release).
- **Local Linux AppImage build**:
  ```bash
  pip install pyinstaller
  ./packaging/build_appimage.sh 0.1.0
  ```
