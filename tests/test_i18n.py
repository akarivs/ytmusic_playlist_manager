"""Unit and integrity tests for the enterprise i18n module and JSON locale catalogs."""

from __future__ import annotations

import ast
import re
import string
from pathlib import Path

from ytm_manager.config.settings import LanguageMode
from ytm_manager.i18n import (
    available_languages,
    get_language,
    load_catalog,
    set_language,
    tr,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
UI_ROOT = PROJECT_ROOT / "src" / "ytm_manager" / "ui"


def _extract_placeholders(template: str) -> set[str]:
    return {
        field_name
        for _, field_name, _, _ in string.Formatter().parse(template)
        if field_name is not None
    }


def test_available_languages_cover_enum() -> None:
    """Every LanguageMode enum member must have a loadable JSON locale catalog."""
    langs = available_languages()
    for mode in LanguageMode:
        assert mode in langs
        catalog = load_catalog(mode)
        assert isinstance(catalog, dict)
        assert len(catalog) > 0


def test_locale_catalogs_have_identical_keys_and_placeholders() -> None:
    """English and Ukrainian catalogs must have 100% key and placeholder parity."""
    en_catalog = load_catalog(LanguageMode.EN)
    uk_catalog = load_catalog(LanguageMode.UK)

    en_keys = set(en_catalog.keys())
    uk_keys = set(uk_catalog.keys())

    assert en_keys == uk_keys, (
        f"Catalog key mismatch: en_only={sorted(en_keys - uk_keys)}, "
        f"uk_only={sorted(uk_keys - en_keys)}"
    )

    for key in sorted(en_keys):
        en_val = en_catalog[key]
        uk_val = uk_catalog[key]
        assert en_val.strip(), f"Empty EN translation for key '{key}'"
        assert uk_val.strip(), f"Empty UK translation for key '{key}'"
        assert _extract_placeholders(en_val) == _extract_placeholders(uk_val), (
            f"Placeholder mismatch for key '{key}': "
            f"en={_extract_placeholders(en_val)} vs uk={_extract_placeholders(uk_val)}"
        )
        # Qt QAction interprets single '&' as a keyboard mnemonic (rendering '& ' as '_')
        if key.startswith(("menu.", "table.ctx.")) or ".ctx_" in key:
            assert "& " not in en_val and "& " not in uk_val, (
                f"Unescaped Qt mnemonic '& ' in menu/action key '{key}'"
            )


def test_all_static_tr_calls_exist_with_matching_kwargs() -> None:
    """Every static tr('key', ...) call across src/ must match a real key and its placeholders."""
    en_catalog = load_catalog(LanguageMode.EN)
    src_root = PROJECT_ROOT / "src" / "ytm_manager"

    missing_keys: list[str] = []
    kwarg_errors: list[str] = []

    for py_file in sorted(src_root.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            fn_name = (
                fn.id
                if isinstance(fn, ast.Name)
                else (fn.attr if isinstance(fn, ast.Attribute) else None)
            )
            if fn_name != "tr" or not node.args:
                continue
            first_arg = node.args[0]
            if not (isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str)):
                continue
            key = first_arg.value
            if key not in en_catalog:
                missing_keys.append(f"{py_file.name}:{node.lineno}: {key}")
                continue
            expected = _extract_placeholders(en_catalog[key])
            provided = {kw.arg for kw in node.keywords if kw.arg is not None}
            if expected != provided:
                kwarg_errors.append(
                    f"{py_file.name}:{node.lineno}: {key} expected={expected} got={provided}"
                )

    assert not missing_keys, f"Unknown i18n keys referenced: {missing_keys}"
    assert not kwarg_errors, f"Mismatched i18n kwargs: {kwarg_errors}"


def test_no_inline_language_branches_or_cyrillic_in_ui_code() -> None:
    """UI source files must not hardcode is_en ternaries or inline Ukrainian copy."""
    cyrillic_re = re.compile(r"[\u0400-\u04FF]")
    inline_branch_re = re.compile(r"\bis_en\b")

    violations: list[str] = []
    for py_file in sorted(UI_ROOT.rglob("*.py")):
        for lineno, line in enumerate(py_file.read_text(encoding="utf-8").splitlines(), start=1):
            if inline_branch_re.search(line):
                violations.append(f"{py_file.relative_to(PROJECT_ROOT)}:{lineno}: is_en branch")
            if cyrillic_re.search(line):
                violations.append(f"{py_file.relative_to(PROJECT_ROOT)}:{lineno}: Cyrillic text")

    assert not violations, "Hardcoded localization found in UI:\n" + "\n".join(violations)


def test_runtime_language_switching_and_fallback() -> None:
    """set_language switches tr() output immediately and unknown keys fall back safely."""
    previous = get_language()
    try:
        set_language(LanguageMode.EN)
        assert get_language() == LanguageMode.EN
        assert tr("common.close") == "Close"
        assert tr("sidebar.tracks_count", count=42) == "42 tracks"

        set_language(LanguageMode.UK)
        assert get_language() == LanguageMode.UK
        assert tr("common.close") == "Закрити"
        assert tr("sidebar.tracks_count", count=42) == "42 треків"

        # Unknown key falls back to the key string itself without raising
        assert tr("nonexistent.sample.key") == "nonexistent.sample.key"
        # Missing formatting kwargs do not crash the UI
        assert "{count}" in tr("sidebar.tracks_count")
    finally:
        set_language(previous)
