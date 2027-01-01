"""Backup and export utilities for YouTube Music playlists (CSV and JSON)."""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from ytm_manager.domain.exceptions import YtmManagerError
from ytm_manager.domain.models import CatalogTrack, Playlist, PlaylistTrack, utc_now

_YT_VIDEO_ID_RE = re.compile(r"(?:[?&]v=|youtu\.be/)([A-Za-z0-9_-]{6,})")


@dataclass(frozen=True)
class ImportedPlaylist:
    """Playlist snapshot parsed from a JSON or CSV backup file."""

    title: str
    description: str = ""
    privacy: str = "PRIVATE"
    tracks: list[CatalogTrack] = field(default_factory=list)


def _track_url(video_id: str) -> str:
    return f"https://music.youtube.com/watch?v={video_id}"


def export_playlist_csv(
    playlist: Playlist,
    tracks: list[PlaylistTrack],
    output_path: Path,
) -> int:
    """Export a single playlist to UTF-8 BOM CSV (Excel-friendly). Returns exported row count."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "position",
                "playlist",
                "title",
                "artists",
                "album",
                "duration",
                "video_id",
                "url",
                "is_available",
            ]
        )
        for track in tracks:
            writer.writerow(
                [
                    track.position + 1,
                    playlist.title,
                    track.title,
                    track.artists,
                    track.album,
                    track.duration,
                    track.video_id,
                    _track_url(track.video_id),
                    "yes" if track.is_available else "no",
                ]
            )
    return len(tracks)


def export_playlist_json(
    playlist: Playlist,
    tracks: list[PlaylistTrack],
    output_path: Path,
) -> int:
    """Export a single playlist snapshot to formatted JSON. Returns exported track count."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "exported_at": utc_now().isoformat(),
        "playlist": {
            "playlist_id": playlist.playlist_id,
            "title": playlist.title,
            "description": playlist.description,
            "privacy": playlist.privacy,
            "track_count": len(tracks),
        },
        "tracks": [
            {
                "position": t.position + 1,
                "video_id": t.video_id,
                "title": t.title,
                "artists": t.artists,
                "album": t.album,
                "duration": t.duration,
                "duration_seconds": t.duration_seconds,
                "is_available": t.is_available,
                "url": _track_url(t.video_id),
            }
            for t in tracks
        ],
    }
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return len(tracks)


def export_library_csv(
    playlists_with_tracks: list[tuple[Playlist, list[PlaylistTrack]]],
    output_path: Path,
) -> int:
    """Export all cached playlists into a single flat CSV backup. Returns total track count."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "playlist_id",
                "playlist",
                "position",
                "title",
                "artists",
                "album",
                "duration",
                "video_id",
                "url",
                "is_available",
            ]
        )
        for playlist, tracks in playlists_with_tracks:
            for track in tracks:
                writer.writerow(
                    [
                        playlist.playlist_id,
                        playlist.title,
                        track.position + 1,
                        track.title,
                        track.artists,
                        track.album,
                        track.duration,
                        track.video_id,
                        _track_url(track.video_id),
                        "yes" if track.is_available else "no",
                    ]
                )
                total += 1
    return total


def export_library_json(
    playlists_with_tracks: list[tuple[Playlist, list[PlaylistTrack]]],
    output_path: Path,
) -> int:
    """Export all cached playlists into a structured JSON backup. Returns total track count."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    playlists_payload = []
    for playlist, tracks in playlists_with_tracks:
        total += len(tracks)
        playlists_payload.append(
            {
                "playlist_id": playlist.playlist_id,
                "title": playlist.title,
                "description": playlist.description,
                "privacy": playlist.privacy,
                "track_count": len(tracks),
                "tracks": [
                    {
                        "position": t.position + 1,
                        "video_id": t.video_id,
                        "title": t.title,
                        "artists": t.artists,
                        "album": t.album,
                        "duration": t.duration,
                        "duration_seconds": t.duration_seconds,
                        "is_available": t.is_available,
                        "url": _track_url(t.video_id),
                    }
                    for t in tracks
                ],
            }
        )

    payload = {
        "exported_at": utc_now().isoformat(),
        "playlist_count": len(playlists_with_tracks),
        "total_tracks": total,
        "playlists": playlists_payload,
    }
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return total


def _extract_video_id(raw_vid: str, raw_url: str) -> str:
    vid = raw_vid.strip()
    if vid:
        return vid
    match = _YT_VIDEO_ID_RE.search(raw_url.strip())
    return match.group(1) if match else ""


def _parse_duration_sec(duration_str: str, fallback: object = None) -> int:
    if isinstance(fallback, int) and fallback >= 0:
        return fallback
    if isinstance(fallback, str) and fallback.strip().isdigit():
        return int(fallback.strip())
    parts = [p.strip() for p in duration_str.split(":") if p.strip()]
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return 0
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    if len(nums) == 3:
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return 0


def parse_backup_file(input_path: Path) -> list[ImportedPlaylist]:
    """Parse single-playlist or full-library JSON/CSV backups exported by YTM Playlist Studio."""
    if not input_path.exists():
        raise YtmManagerError(f"Backup file not found: {input_path}")

    suffix = input_path.suffix.lower()
    if suffix == ".json":
        return _parse_json_backup(input_path)
    if suffix == ".csv":
        return _parse_csv_backup(input_path)
    raise YtmManagerError(f"Unsupported backup file format: {suffix or 'unknown'}")


def _parse_track_dict(entry: dict) -> CatalogTrack | None:
    vid = _extract_video_id(str(entry.get("video_id") or ""), str(entry.get("url") or ""))
    if not vid:
        return None
    duration = str(entry.get("duration") or "").strip()
    return CatalogTrack(
        video_id=vid,
        title=str(entry.get("title") or vid).strip(),
        artists=str(entry.get("artists") or "").strip(),
        album=str(entry.get("album") or "").strip(),
        duration=duration,
        duration_seconds=_parse_duration_sec(duration, entry.get("duration_seconds")),
    )


def _parse_json_backup(input_path: Path) -> list[ImportedPlaylist]:
    try:
        raw = json.loads(input_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise YtmManagerError(f"Invalid JSON backup file: {exc}") from exc

    if not isinstance(raw, dict):
        raise YtmManagerError("Invalid JSON backup structure: expected top-level object.")

    # Format 1: Full-library backup {"playlists": [{"title": ..., "tracks": [...]}]}
    if isinstance(raw.get("playlists"), list):
        imported: list[ImportedPlaylist] = []
        for entry in raw["playlists"]:
            if not isinstance(entry, dict):
                continue
            tracks = [
                t
                for item in (entry.get("tracks") or [])
                if isinstance(item, dict) and (t := _parse_track_dict(item)) is not None
            ]
            if not tracks:
                continue
            imported.append(
                ImportedPlaylist(
                    title=str(entry.get("title") or input_path.stem).strip(),
                    description=str(entry.get("description") or "").strip(),
                    privacy=str(entry.get("privacy") or "PRIVATE").upper(),
                    tracks=tracks,
                )
            )
        if not imported:
            raise YtmManagerError("No valid tracks with video_id found in JSON backup.")
        return imported

    # Format 2: Single-playlist backup {"playlist": {...}, "tracks": [...]}
    if isinstance(raw.get("tracks"), list):
        pl_meta = raw.get("playlist") if isinstance(raw.get("playlist"), dict) else {}
        tracks = [
            t
            for item in raw["tracks"]
            if isinstance(item, dict) and (t := _parse_track_dict(item)) is not None
        ]
        if not tracks:
            raise YtmManagerError("No valid tracks with video_id found in JSON backup.")
        return [
            ImportedPlaylist(
                title=str(pl_meta.get("title") or input_path.stem).strip(),
                description=str(pl_meta.get("description") or "").strip(),
                privacy=str(pl_meta.get("privacy") or "PRIVATE").upper(),
                tracks=tracks,
            )
        ]

    raise YtmManagerError("Unrecognized JSON backup format.")


def _parse_csv_backup(input_path: Path) -> list[ImportedPlaylist]:
    try:
        with input_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                raise YtmManagerError("CSV backup file is empty.")

            grouped: dict[str, list[CatalogTrack]] = {}
            for row in reader:
                norm = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
                vid = _extract_video_id(norm.get("video_id", ""), norm.get("url", ""))
                if not vid:
                    continue
                pl_title = norm.get("playlist") or input_path.stem
                duration = norm.get("duration", "")
                track = CatalogTrack(
                    video_id=vid,
                    title=norm.get("title") or vid,
                    artists=norm.get("artists", ""),
                    album=norm.get("album", ""),
                    duration=duration,
                    duration_seconds=_parse_duration_sec(duration, norm.get("duration_seconds")),
                )
                grouped.setdefault(pl_title, []).append(track)
    except OSError as exc:
        raise YtmManagerError(f"Failed to read CSV backup: {exc}") from exc

    if not grouped:
        raise YtmManagerError("No valid tracks with video_id or YouTube URL found in CSV backup.")

    return [
        ImportedPlaylist(title=title, tracks=tracks)
        for title, tracks in grouped.items()
    ]
