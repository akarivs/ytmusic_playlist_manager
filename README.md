# YTM Playlist Studio

Cross-platform desktop playlist manager for **YouTube Music** built with **Python + PySide6 (Qt 6)**, a local SQLite cache, a transactional sync outbox, and transparent per-track server acceptance tracking.

The interface follows [DESIGN.md](DESIGN.md) (Google Material Design 3 principles, quiet-by-default data tables, and full High-DPI / 4K scaling support).

---

## Features

- **Full library sync**: Downloads all playlists and complete track lists (without the default 100-track truncation) into a local SQLite WAL database.
- **Bulk playlist operations**:
  - Bulk remove, copy, and idempotent two-phase move between playlists (adds to target first, then removes from source, preventing duplicates on retry).
  - One-click duplicate detection and staged removal.
  - **Russian music filter**: Two-tier transparent scanner (high/medium confidence with explicit match reasons) plus a persistent user allowlist/blocklist (`ru_filter_rules.json`).
  - **Liked Songs (`LM`) coverage tracker**: Highlights liked tracks that are not yet added to any other playlist, with quick filters and live updates as you copy tracks out.
  - **Sorting**: Instant local view sorting as well as native YouTube Music server-side sorting by date added (`NEWEST_FIRST` / `NEWEST_LAST`), title, or artist.
- **Transparent server sync status**:
  - Synced tracks render quietly in the table while staged additions, staged removals, in-flight requests, and failures stand out with semantic status badges.
  - Right-hand **Sync Activity** drawer separates the **Pending Queue** (with per-item *Retry* / *Discard* actions) from **Confirmed History** (with exact server acceptance timestamps).
  - Supports both safe review-then-push batch mode (`BATCH_SIZE = 20`) and optional auto-sync.
- **Single-window official web player**: Double-clicking a track (or pressing `Enter`) opens the official `music.youtube.com` web player inside one reusable `QtWebEngine` window instead of spawning dozens of browser tabs.
- **High-DPI & theming**: Logical `pt` typography, native `devicePixelRatio` vector SVG icons, runtime UI scale selector (`100%` / `115%` / `125%` / `150%`, `Ctrl++` / `Ctrl+-`), and Light/Dark Material 3 themes.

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
├── infrastructure/
│   ├── logging_setup.py            # Rotating file + console logging
│   ├── storage/repository.py       # Thread-safe SQLite WAL repository & sync outbox
│   └── youtube/
│       ├── protocol.py             # MusicProvider protocol for DI & testing
│       ├── auth.py                 # Fetch/cURL/raw header & cookie parser -> browser.json
│       ├── client.py               # Live ytmusicapi adapter
│       └── demo_provider.py        # Isolated in-memory sandbox server for Demo mode
├── services/
│   ├── playlist_service.py         # Local staging mutations, deduplication, undo/discard
│   └── sync_service.py             # Pull reconciliation, batched push, server-side sorting
└── ui/
    ├── design/                     # Material 3 tokens, QSS generator, HiDPI SVG icons
    ├── models/                     # TrackTableModel & TrackFilterProxyModel
    ├── delegates/                  # Quiet-by-default sync status & playlist membership delegates
    ├── dialogs/                    # Auth, Transfer, NewPlaylist, Duplicates, RU Filter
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
