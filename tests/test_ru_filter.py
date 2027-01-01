"""Unit tests for the Russian music detector and custom allowlist/blocklist rules."""

from __future__ import annotations

from pathlib import Path

from ytm_manager.domain.models import PlaylistTrack
from ytm_manager.domain.ru_filter import (
    RuFilterRules,
    RuMatchConfidence,
    analyze_track,
    load_ru_rules,
    save_ru_rules,
    scan_tracks_for_ru,
)


def _track(title: str, artists: str, album: str = "", pos: int = 0) -> PlaylistTrack:
    return PlaylistTrack(
        row_id=f"pl::sv::{pos}",
        playlist_id="pl",
        video_id=f"v{pos}",
        title=title,
        artists=artists,
        album=album,
        position=pos,
    )


def test_ukrainian_and_western_tracks_are_not_flagged() -> None:
    clean_tracks = [
        _track("Там, де нас нема", "Океан Ельзи", "Там, де нас нема", 0),
        _track("Квіти в волоссі", "Бумбокс", "Family Бізнес", 1),
        _track("Спи собі сама", "Скрябін", "Натура", 2),
        _track("Misto", "ONUKA", "ONUKA", 3),
        _track("Мальви", "Жадан і Собаки", "Мадонна", 4),
        _track("Midnight City", "M83", "Hurry Up, We're Dreaming", 5),
        _track("Instant Crush", "Daft Punk, Julian Casablancas", "Random Access Memories", 6),
    ]
    assert scan_tracks_for_ru(clean_tracks) == []


def test_detects_russian_exclusive_letters_as_high_confidence() -> None:
    t = _track("Мы ждём перемен", "Невідомий гурт", "", 0)
    match = analyze_track(t)
    assert match is not None
    assert match.confidence == RuMatchConfidence.HIGH
    assert "ы" in match.reason or "ё" in match.reason


def test_detects_builtin_russian_artists_cyrillic_and_latin() -> None:
    t1 = _track("Track 1", "Oxxxymiron", "", 0)
    t2 = _track("Track 2", "Miyagi, Andy Panda", "", 1)
    t3 = _track("Сансара", "Баста", "", 2)

    for tr in (t1, t2, t3):
        match = analyze_track(tr)
        assert match is not None
        assert match.confidence == RuMatchConfidence.HIGH


def test_detects_russian_words_without_ukrainian_letters_as_medium() -> None:
    t = _track("Город и дождь", "Проект Альфа", "", 0)
    match = analyze_track(t)
    assert match is not None
    assert match.confidence == RuMatchConfidence.MEDIUM


def test_custom_allowlist_and_blocklist_persistence(tmp_path: Path) -> None:
    rules_path = tmp_path / "ru_rules.json"
    rules = RuFilterRules()
    rules.add_blocked("Custom RU Band")
    rules.add_allowed("Кино")
    save_ru_rules(rules, rules_path)

    loaded = load_ru_rules(rules_path)
    assert analyze_track(_track("Song", "Custom RU Band"), loaded) is not None
    assert analyze_track(_track("Группа крови", "Кино"), loaded) is None


def test_whitelist_multi_artist_and_generic_artist_tracks_persist(tmp_path: Path) -> None:
    rules_path = tmp_path / "ru_rules_multi.json"
    rules = RuFilterRules()

    collab = _track("Мы вместе", "Artist A, Artist B", "", 0)
    generic = _track("Мы вместе", "Невідомий виконавець", "", 1)
    assert analyze_track(collab, rules) is not None
    assert analyze_track(generic, rules) is not None

    rules.add_allowed_track(collab)
    rules.add_allowed_track(generic)
    save_ru_rules(rules, rules_path)

    reloaded = load_ru_rules(rules_path)
    assert analyze_track(collab, reloaded) is None
    assert analyze_track(generic, reloaded) is None
    # Generic artist placeholder must NOT be added to allowed_artists globally
    assert "невідомий виконавець" not in reloaded.allowed_artists
    other_generic = _track("Другая песня ё", "Невідомий виконавець", "", 2)
    assert analyze_track(other_generic, reloaded) is not None


def test_ru_rules_remove_allowed_blocked_and_labels_persist(tmp_path: Path) -> None:
    rules_path = tmp_path / "ru_rules_edit.json"
    rules = RuFilterRules()
    t = _track("Мы вместе", "Band X", "", 0)
    rules.add_allowed_track(t, include_artists=True)
    rules.add_blocked("Evil Band")
    save_ru_rules(rules, rules_path)

    loaded = load_ru_rules(rules_path)
    assert "band x" in loaded.allowed_artists
    assert "evil band" in loaded.blocked_artists
    assert t.video_id in loaded.allowed_video_ids
    assert "Мы вместе" in loaded.allowed_video_labels.get(t.video_id, "")

    loaded.remove_allowed("Band X")
    loaded.remove_blocked("Evil Band")
    loaded.remove_allowed_video(t.video_id)
    save_ru_rules(loaded, rules_path)

    reloaded = load_ru_rules(rules_path)
    assert not reloaded.allowed_artists
    assert not reloaded.blocked_artists
    assert not reloaded.allowed_video_ids
    assert not reloaded.allowed_video_labels
    assert analyze_track(t, reloaded) is not None
