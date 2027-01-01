"""XDG-compliant application paths and persisted user preferences."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path


class ThemeMode(StrEnum):
    LIGHT = "light"
    DARK = "dark"


class LanguageMode(StrEnum):
    UK = "uk"
    EN = "en"


@dataclass
class AppSettings:
    """User-configurable runtime preferences and window layout persisted to JSON."""

    theme: ThemeMode = ThemeMode.LIGHT
    language: LanguageMode = LanguageMode.UK
    ui_scale: float = 1.0  # Allowed: 1.0, 1.15, 1.25, 1.5
    auto_sync: bool = False
    demo_mode: bool = False
    auth_file: str = ""
    last_playlist_id: str = ""
    show_sync_drawer: bool = True
    show_thumbnails: bool = True
    window_width: int = 0
    window_height: int = 0
    splitter_sizes: list[int] = field(default_factory=list)
    column_widths: dict[str, int] = field(default_factory=dict)

    @property
    def data_dir(self) -> Path:
        xdg_data = os.environ.get("XDG_DATA_HOME")
        base = Path(xdg_data) if xdg_data else Path.home() / ".local" / "share"
        path = base / "ytm_playlist_studio"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def config_dir(self) -> Path:
        xdg_cfg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg_cfg) if xdg_cfg else Path.home() / ".config"
        path = base / "ytm_playlist_studio"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def log_dir(self) -> Path:
        path = self.data_dir / "logs"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def web_profile_dir(self) -> Path:
        path = self.data_dir / "web_profile"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def thumbnail_cache_dir(self) -> Path:
        path = self.data_dir / "thumbnails"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def db_path(self) -> Path:
        """Keep demo workspace strictly isolated from the live YouTube Music database."""
        filename = "demo_workspace.db" if self.demo_mode else "library.db"
        return self.data_dir / filename

    @property
    def default_auth_path(self) -> Path:
        return self.config_dir / "browser.json"

    @property
    def ru_rules_path(self) -> Path:
        return self.config_dir / "ru_filter_rules.json"

    @property
    def resolved_auth_path(self) -> Path:
        if self.auth_file:
            return Path(self.auth_file).expanduser()
        return self.default_auth_path


def _settings_file_path() -> Path:
    xdg_cfg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_cfg) if xdg_cfg else Path.home() / ".config"
    directory = base / "ytm_playlist_studio"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "settings.json"


def load_settings(path: Path | None = None) -> AppSettings:
    """Load persisted settings from disk, falling back to safe defaults."""
    target = path or _settings_file_path()
    if not target.exists():
        return AppSettings()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        theme_val = raw.get("theme", ThemeMode.LIGHT.value)
        valid_themes = {m.value for m in ThemeMode}
        theme = ThemeMode(theme_val) if theme_val in valid_themes else ThemeMode.LIGHT

        lang_val = raw.get("language", LanguageMode.UK.value)
        valid_langs = {m.value for m in LanguageMode}
        language = LanguageMode(lang_val) if lang_val in valid_langs else LanguageMode.UK

        ui_scale = float(raw.get("ui_scale", 1.0))
        if ui_scale not in (1.0, 1.15, 1.25, 1.5):
            ui_scale = 1.0

        splitter_raw = raw.get("splitter_sizes", [])
        splitter_sizes = (
            [int(v) for v in splitter_raw if isinstance(v, (int, float)) and int(v) > 0]
            if isinstance(splitter_raw, list)
            else []
        )

        col_raw = raw.get("column_widths", {})
        column_widths = (
            {
                str(k): int(v)
                for k, v in col_raw.items()
                if isinstance(v, (int, float)) and int(v) >= 32
            }
            if isinstance(col_raw, dict)
            else {}
        )

        return AppSettings(
            theme=theme,
            language=language,
            ui_scale=ui_scale,
            auto_sync=bool(raw.get("auto_sync", False)),
            demo_mode=bool(raw.get("demo_mode", False)),
            auth_file=str(raw.get("auth_file", "")),
            last_playlist_id=str(raw.get("last_playlist_id", "")),
            show_sync_drawer=bool(raw.get("show_sync_drawer", True)),
            show_thumbnails=bool(raw.get("show_thumbnails", True)),
            window_width=max(0, int(raw.get("window_width", 0))),
            window_height=max(0, int(raw.get("window_height", 0))),
            splitter_sizes=splitter_sizes,
            column_widths=column_widths,
        )
    except (OSError, ValueError, TypeError):
        return AppSettings()


def save_settings(settings: AppSettings, path: Path | None = None) -> None:
    """Persist settings atomically to disk."""
    target = path or _settings_file_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    data = asdict(settings)
    data["theme"] = settings.theme.value
    data["language"] = settings.language.value
    tmp_path = target.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp_path.replace(target)
