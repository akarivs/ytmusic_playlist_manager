"""Dedicated enterprise localization package backed by external JSON locale catalogs."""

from ytm_manager.i18n.loader import (
    available_languages,
    get_language,
    load_catalog,
    set_language,
    tr,
)

__all__ = [
    "available_languages",
    "get_language",
    "load_catalog",
    "set_language",
    "tr",
]
