"""Backup and export utilities for YouTube Music playlists (CSV and JSON)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from ytm_manager.domain.models import Playlist, PlaylistTrack, utc_now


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
