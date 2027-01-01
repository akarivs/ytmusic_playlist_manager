# DESIGN.md — YTM Playlist Studio

Design specification grounded in **Google Material Design 3** principles for desktop productivity applications (inspired by Google Workspace, Chrome, and YouTube Music Studio).

---

## 1. Design Philosophy

1. **Clarity over decoration** — Zero visual noise: no decorative gradients, no neon accents, no emojis as UI icons, and no redundant nested borders. Hierarchy comes from tonal surface contrast, typography weight, and spacing.
2. **State transparency first** — The primary user anxiety when managing remote playlists is *"Did YouTube Music actually accept my change?"* Every track row, playlist item, and queued operation exposes an unambiguous, color-coded + text-labeled sync state.
3. **Batch safety by default** — Destructive actions (bulk delete, move, deduplicate) stage locally in a persistent outbox first, allowing inspection or undo before pushing to the server (with optional auto-sync).
4. **High-DPI native legibility** — Every dimension scales cleanly across 1080p, 1440p, and 4K displays (100%–250% DPI). Typography uses logical `pt` units, icons are vector SVGs rasterized at native `devicePixelRatio`, and the app exposes a manual UI Scale override (`100%`, `115%`, `125%`, `150%`) for Linux fractional-scaling environments.

---

## 2. Color System (Material 3 Tonal Roles)

All colors are defined centrally in `src/ytm_manager/ui/design/tokens.py`. Hardcoded hex literals inside widgets or delegates are prohibited.

### Light Theme (Default)

| Token | Hex | Usage |
|---|---|---|
| `surface` | `#FFFFFF` | Main track table canvas, dialogs |
| `surface_container_low` | `#F8F9FA` | Navigation sidebar, secondary panels |
| `surface_container` | `#F1F3F4` | Search fields, inactive filter chips, table header |
| `surface_container_high` | `#E8EAED` | Subtle hover surfaces, dividers |
| `surface_container_highest` | `#DFE3E8` | Pressed/active neutral controls |
| `on_surface` | `#202124` | Primary text (track titles, headings) |
| `on_surface_variant` | `#5F6368` | Secondary metadata (artist, album, duration, captions) |
| `outline` | `#747775` | Focused/explicit input borders |
| `outline_variant` | `#DADCE0` | Hairline 1px section dividers |
| `primary` | `#1A73E8` | Primary CTA ("Sync changes"), active focus ring |
| `on_primary` | `#FFFFFF` | Text/icons on primary fill |
| `primary_container` | `#E8F0FE` | Active playlist selection, active contextual bar |
| `on_primary_container` | `#174EA6` | Text/icons inside primary container |

### Dark Theme

| Token | Hex | Usage |
|---|---|---|
| `surface` | `#131314` | Main canvas |
| `surface_container_low` | `#1B1C1F` | Navigation sidebar, activity drawer |
| `surface_container` | `#232529` | Inputs, table header |
| `surface_container_high` | `#2D3035` | Hover states |
| `surface_container_highest` | `#373B42` | Pressed neutral controls |
| `on_surface` | `#E8EAED` | Primary text |
| `on_surface_variant` | `#9AA0A6` | Secondary metadata |
| `outline` | `#8E918F` | Input borders |
| `outline_variant` | `#3C4043` | Hairline dividers |
| `primary` | `#8AB4F8` | Primary CTA |
| `on_primary` | `#062E6F` | Text on primary |
| `primary_container` | `#1E3A5F` | Active selection container |
| `on_primary_container` | `#D2E3FC` | Text on primary container |

### Semantic Sync Status Tokens

| State | Light BG / FG | Dark BG / FG | Meaning |
|---|---|---|---|
| **Synced / Accepted** | `#E6F4EA` / `#137333` | `#133120` / `#81C995` | Confirmed on YouTube Music server |
| **Pending (Local)** | `#FEF7E0` / `#B06000` | `#3A2B0E` / `#FDD663` | Staged locally, waiting to push |
| **Syncing** | `#E8F0FE` / `#1967D2` | `#173052` / `#8AB4F8` | Network request currently in flight |
| **Failed / Danger** | `#FCE8E6` / `#C5221F` | `#3F1A18` / `#F28B82` | Server rejected or network failed; retryable |

---

## 3. Spatial Grid & Layout Proportions

Built on a strict **4px / 8px spatial rhythm** (multiplied by the user UI scale factor):

- **Window default size**: `1360 × 860` logical px (`1120 × 700` minimum).
- **Three-zone workspace**:
  1. **Navigation Sidebar** (`276px` default, resizable `220–360px`): Account status chip, Quick Sync trigger, Search playlists, Playlist list with track count + pending delta badge.
  2. **Primary Workspace** (fluid center):
     - Header bar (`16px` vertical padding, `24px` horizontal): Playlist title, track count, sync summary pill, Refresh / Dedupe / New Playlist actions.
     - Search & Filter toolbar (`8px` gap): Live track search and segmented sync-status filters (`All`, `Pending`, `Failed`, `Synced`; or `Unassigned` / `In playlists` for Liked Songs).
     - Contextual Selection Bar (appears cleanly when ≥1 track is selected): Selected count, **Play**, **Move**, **Copy**, **Remove**, **Discard local changes**, **Clear selection**.
     - Track Data Table: `46px` row height (comfortable for HiDPI reading), `8px` horizontal cell padding, crisp hover & selection tint, zero vertical gridlines, subtle horizontal hairlines.
  3. **Sync Activity Drawer** (`340px` collapsible right pane):
     - Top summary strip: Pending count / Accepted count / Failed count + `Sync changes` button.
     - Tabbed list: **Queue (Pending & Failed)** and **Confirmed (Accepted)**.
     - Per-operation cards showing action type, track & playlist names, timestamp, server response status, and single-item Retry / Discard buttons.

### Spacing Scale

| Token | Base Value | Usage |
|---|---|---|
| `space_1` | `4px` | Micro gaps (icon-to-badge, stacked tight labels) |
| `space_2` | `8px` | Element gaps inside toolbars, chip spacing |
| `space_3` | `12px` | Card internal gaps, table cell horizontal padding |
| `space_4` | `16px` | Section padding, dialog margins, sidebar padding |
| `space_6` | `24px` | Workspace header horizontal padding, major separation |

### Corner Radii (Intentional Shape Hierarchy)

Shape communicates control role — do **not** pill-round every element:

| Token | Value | Usage |
|---|---|---|
| `radius_sm` | `6px` | Status badges, filter chips, checkboxes, scrollbar handles |
| `radius_md` | `8px` | Action buttons, inputs, search fields, list rows, dropdowns |
| `radius_lg` | `12px` | Cards, dialogs, contextual action bar |
| `radius_pill` | `18px` | Reserved strictly for circular transport/icon controls (e.g. Play button) |

### Quiet-by-Default Data Table Rule

- Synced tracks (the baseline 95%+ state) render **quietly** with a muted checkmark and zero colored background fill.
- Tonal status containers (amber, blue, red) are reserved exclusively for **exceptions and in-flight changes** (`PENDING_REMOVE`, `PENDING_ADD`, `SYNCING`, `FAILED`, `Not in any playlist`) so pending work pops immediately without visual fatigue.

---

## 4. Typography Scale

Primary font stack: `Google Sans`, `Inter`, `Noto Sans`, `Segoe UI`, `Ubuntu`, sans-serif.

| Role | Size (pt) | Weight | Usage |
|---|---|---|---|
| `headline_small` | `17pt` | `600` (SemiBold) | Active playlist title |
| `title_medium` | `12.5pt` | `600` (SemiBold) | Dialog titles, sidebar/drawer section headers |
| `body_large` | `10.5pt` | `500` / `400` | Track title, primary list items |
| `body_medium` | `10pt` | `400` | Artist, album, inputs, buttons, menu items |
| `label_medium` | `9pt` | `600` | Status chips, table column headers, badges |
| `label_small` | `8.5pt` | `500` | Timestamps, secondary counters |

---

## 5. Iconography

- Monochrome vector SVG icons (`24×24` viewBox, `1.8px` stroke, round linecaps/joins) modeled on **Google Material Symbols**.
- Rendered dynamically in `icons.py` using `QSvgRenderer` with current theme ink color and native `devicePixelRatio` — ensuring crisp edges at any monitor DPI.

---

## 6. Interaction & Accessibility Rules

- **Non-blocking UI**: All network I/O (`ytmusicapi` calls) executes on background worker threads (`QThreadPool`). The main UI thread only renders SQLite state and dispatches commands.
- **Keyboard shortcuts**:
  - `Ctrl+F`: Focus track search
  - `Ctrl+A`: Select all visible tracks
  - `Delete`: Stage selected tracks for removal
  - `Ctrl+S`: Push pending changes to YouTube Music
  - `Ctrl+R`: Refresh current playlist from server
  - `Ctrl+Z`: Undo/discard pending changes on selected tracks
  - `Ctrl++` / `Ctrl+-`: Adjust UI scale factor
- **Visual distinction of staged removals**: Rows marked `PENDING_REMOVE` remain visible with muted text + strikethrough + amber status chip until confirmed removed by the server, preventing accidental silent data loss.
