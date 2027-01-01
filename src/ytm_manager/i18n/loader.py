"""Locale JSON catalog loader and key-based translation lookup."""

from __future__ import annotations

import json
import logging
import sys
from functools import lru_cache
from importlib import resources
from pathlib import Path

from ytm_manager.config.settings import LanguageMode

logger = logging.getLogger(__name__)

_DEFAULT_FALLBACK = LanguageMode.EN
_CURRENT_LANGUAGE: LanguageMode = LanguageMode.UK


def available_languages() -> tuple[LanguageMode, ...]:
    """Return all supported UI languages."""
    return (LanguageMode.UK, LanguageMode.EN)


def set_language(lang: LanguageMode | str) -> None:
    """Switch active UI language."""
    global _CURRENT_LANGUAGE
    _CURRENT_LANGUAGE = LanguageMode(lang) if isinstance(lang, str) else lang


def get_language() -> LanguageMode:
    """Return currently active UI language."""
    return _CURRENT_LANGUAGE


@lru_cache(maxsize=8)
def load_catalog(lang: LanguageMode) -> dict[str, str]:
    """Load and cache a flat dot-namespaced key->string catalog from locales/<lang>.json."""
    filename = f"{lang.value}.json"
    raw_text: str
    try:
        locale_file = resources.files("ytm_manager.i18n.locales").joinpath(filename)
        raw_text = locale_file.read_text(encoding="utf-8")
    except (FileNotFoundError, ModuleNotFoundError, TypeError):
        meipass = getattr(sys, "_MEIPASS", None)
        if not meipass:
            raise
        bundled = Path(meipass) / "ytm_manager" / "i18n" / "locales" / filename
        raw_text = bundled.read_text(encoding="utf-8")

    raw = json.loads(raw_text)
    if not isinstance(raw, dict):
        raise ValueError(f"Locale catalog {filename} must be a JSON object.")
    return {str(k): str(v) for k, v in raw.items()}


def tr(key: str, **kwargs: object) -> str:
    """Resolve translation key for active language with automatic fallback to English, then key."""
    active_catalog = load_catalog(_CURRENT_LANGUAGE)
    template = active_catalog.get(key)
    if template is None:
        fallback_catalog = load_catalog(_DEFAULT_FALLBACK)
        template = fallback_catalog.get(key)
    if template is None:
        logger.warning("Missing i18n key: %s", key)
        return key
    if kwargs:
        try:
            return template.format(**kwargs)
        except KeyError as exc:
            logger.error("Missing placeholder %s for i18n key %s", exc, key)
            return template
    return template
