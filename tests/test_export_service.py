"""Unit tests for CSV and JSON playlist/library backup exporters."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from ytm_manager.services.export_service import (
    export_library_csv,
    export_library_json,
    export_playlist_csv,
    export_playlist_json,
    parse_backup_file,
)
from ytm_manager.services.playlist_service import PlaylistService
from ytm_manager.services.sync_service import SyncService


def test_export_single_playlist_csv_and_json(
    playlist_service: PlaylistService,
    sync_service: SyncService,
    tmp_path: Path,
) -> None:
    sync_service.pull_all()
    pl = playlist_service.get_playlist("PL_DRIVE_NIGHT")
    assert pl is not None
    tracks = playlist_service.list_tracks("PL_DRIVE_NIGHT")

    csv_path = tmp_path / "drive.csv"
    count_csv = export_playlist_csv(pl, tracks, csv_path)
    assert count_csv == len(tracks)
    with csv_path.open("r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(tracks)
    assert rows[0]["title"] == "Nightcall"
    assert rows[0]["url"].startswith("https://music.youtube.com/watch?v=")

    json_path = tmp_path / "drive.json"
    count_json = export_playlist_json(pl, tracks, json_path)
    assert count_json == len(tracks)
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["playlist"]["title"] == pl.title
    assert len(data["tracks"]) == len(tracks)


def test_export_full_library_csv_and_json(
    playlist_service: PlaylistService,
    sync_service: SyncService,
    tmp_path: Path,
) -> None:
    sync_service.pull_all()
    playlists = playlist_service.list_playlists()
    bundle = [(pl, playlist_service.list_tracks(pl.playlist_id)) for pl in playlists]
    expected_total = sum(len(t) for _, t in bundle)

    lib_json = tmp_path / "library.json"
    assert export_library_json(bundle, lib_json) == expected_total
    parsed = json.loads(lib_json.read_text(encoding="utf-8"))
    assert parsed["playlist_count"] == len(playlists)
    assert parsed["total_tracks"] == expected_total

    lib_csv = tmp_path / "library.csv"
    assert export_library_csv(bundle, lib_csv) == expected_total


def test_import_backup_round_trip_json_and_csv(
    playlist_service: PlaylistService,
    sync_service: SyncService,
    tmp_path: Path,
) -> None:
    sync_service.pull_all()
    pl = playlist_service.get_playlist("PL_DRIVE_NIGHT")
    assert pl is not None
    tracks = playlist_service.list_tracks("PL_DRIVE_NIGHT")

    # Single-playlist JSON round-trip
    single_json = tmp_path / "single.json"
    export_playlist_json(pl, tracks, single_json)
    imported_single = parse_backup_file(single_json)
    assert len(imported_single) == 1
    assert imported_single[0].title == pl.title
    assert [t.video_id for t in imported_single[0].tracks] == [t.video_id for t in tracks]

    # Full-library JSON & CSV round-trip
    all_playlists = playlist_service.list_playlists()
    bundle = [(p, playlist_service.list_tracks(p.playlist_id)) for p in all_playlists]
    lib_json = tmp_path / "full.json"
    lib_csv = tmp_path / "full.csv"
    export_library_json(bundle, lib_json)
    export_library_csv(bundle, lib_csv)

    from_json = parse_backup_file(lib_json)
    from_csv = parse_backup_file(lib_csv)
    assert len(from_json) == len(all_playlists)
    assert len(from_csv) == len(all_playlists)
    assert sum(len(p.tracks) for p in from_json) == sum(len(t) for _, t in bundle)
    assert sum(len(p.tracks) for p in from_csv) == sum(len(t) for _, t in bundle)
