"""Unit tests for local staging, bulk edits, deduplication, and undo/discard."""

from __future__ import annotations

import pytest

from ytm_manager.domain.exceptions import YtmManagerError
from ytm_manager.domain.models import OperationStatus, OperationType, TrackSyncState
from ytm_manager.services.playlist_service import PlaylistService
from ytm_manager.services.sync_service import SyncService


def test_bulk_stage_remove_and_discard(
    playlist_service: PlaylistService,
    sync_service: SyncService,
) -> None:
    sync_service.pull_all()
    tracks = playlist_service.list_tracks("PL_FOCUS_DEEP")
    target_rows = [tracks[0].row_id, tracks[1].row_id]

    ops = playlist_service.stage_remove_tracks("PL_FOCUS_DEEP", target_rows)
    assert len(ops) == 2
    assert all(op.op_type == OperationType.REMOVE_TRACK for op in ops)
    assert playlist_service.get_sync_summary().pending == 2

    refreshed = {t.row_id: t for t in playlist_service.list_tracks("PL_FOCUS_DEEP")}
    assert refreshed[target_rows[0]].sync_state == TrackSyncState.PENDING_REMOVE
    assert refreshed[target_rows[1]].sync_state == TrackSyncState.PENDING_REMOVE

    reverted = playlist_service.discard_operations_for_rows([target_rows[0]])
    assert reverted == 1
    assert playlist_service.get_sync_summary().pending == 1
    refreshed_after = {t.row_id: t for t in playlist_service.list_tracks("PL_FOCUS_DEEP")}
    assert refreshed_after[target_rows[0]].sync_state == TrackSyncState.SYNCED


def test_stage_move_tracks_and_rollback(
    playlist_service: PlaylistService,
    sync_service: SyncService,
) -> None:
    sync_service.pull_all()
    src_tracks = playlist_service.list_tracks("PL_FOCUS_DEEP")
    dst_before = len(playlist_service.list_tracks("PL_DRIVE_NIGHT"))

    ops = playlist_service.stage_move_tracks(
        "PL_FOCUS_DEEP",
        "PL_DRIVE_NIGHT",
        [src_tracks[0].row_id, src_tracks[2].row_id],
    )
    assert len(ops) == 2
    assert all(op.op_type == OperationType.MOVE_TRACK for op in ops)

    # Target playlist should immediately reflect staged pending additions
    dst_tracks = playlist_service.list_tracks("PL_DRIVE_NIGHT")
    assert len(dst_tracks) == dst_before + 2
    assert sum(1 for t in dst_tracks if t.sync_state == TrackSyncState.PENDING_ADD) == 2

    # Rollback all pending -> both source and target return to original state
    discarded = playlist_service.discard_all_pending()
    assert discarded == 2
    assert len(playlist_service.list_tracks("PL_DRIVE_NIGHT")) == dst_before
    src_after = playlist_service.list_tracks("PL_FOCUS_DEEP")
    assert all(t.sync_state == TrackSyncState.SYNCED for t in src_after)


def test_liked_playlist_allows_unlike_and_copy_but_blocks_move(
    playlist_service: PlaylistService,
    sync_service: SyncService,
) -> None:
    sync_service.pull_all()
    liked = playlist_service.list_tracks("LM")

    # Removing from Liked Songs stages UNLIKE_TRACK
    unlike_ops = playlist_service.stage_remove_tracks("LM", [liked[0].row_id])
    assert len(unlike_ops) == 1
    assert unlike_ops[0].op_type == OperationType.UNLIKE_TRACK

    # Direct move out of Liked Songs remains blocked (use Copy instead)
    with pytest.raises(YtmManagerError):
        playlist_service.stage_move_tracks("LM", "PL_DRIVE_NIGHT", [liked[1].row_id])

    # Copying FROM Liked Songs to a user playlist is allowed
    ops = playlist_service.stage_copy_tracks("LM", "PL_DRIVE_NIGHT", [liked[1].row_id])
    assert len(ops) == 1
    assert ops[0].status == OperationStatus.PENDING


def test_skip_duplicates_on_copy_and_move(
    playlist_service: PlaylistService,
    sync_service: SyncService,
) -> None:
    sync_service.pull_all()
    liked = playlist_service.list_tracks("LM")
    # vid_004 ("Nightcall") is already in PL_DRIVE_NIGHT; vid_001 is not
    nightcall = next(t for t in liked if t.video_id == "vid_004")
    midnight = next(t for t in liked if t.video_id == "vid_001")

    assert (
        playlist_service.count_existing_in_target(
            "LM", "PL_DRIVE_NIGHT", [nightcall.row_id, midnight.row_id]
        )
        == 1
    )

    # Copy with skip_duplicates=True stages only the 1 new track
    copy_ops = playlist_service.stage_copy_tracks(
        "LM",
        "PL_DRIVE_NIGHT",
        [nightcall.row_id, midnight.row_id],
        skip_duplicates=True,
    )
    assert len(copy_ops) == 1
    assert copy_ops[0].video_id == "vid_001"


def test_global_search_and_top_artists_and_unavailable(
    playlist_service: PlaylistService,
    sync_service: SyncService,
) -> None:
    sync_service.pull_all()

    hits = playlist_service.search_all_tracks("Nightcall")
    assert len(hits) == 2
    assert {h.track.playlist_id for h in hits} == {"LM", "PL_DRIVE_NIGHT"}

    top_artists = playlist_service.get_top_artists("PL_FOCUS_DEEP")
    assert top_artists[0][0] == "Tycho"
    assert top_artists[0][1] == 3  # 2x A Walk + 1x Awake

    # Mark one track unavailable and verify detection
    tracks = playlist_service.list_tracks("PL_DRIVE_NIGHT")
    tracks[0].is_available = False
    playlist_service._repo.upsert_track(tracks[0])
    unavailable = playlist_service.find_unavailable_tracks("PL_DRIVE_NIGHT")
    assert len(unavailable) == 1
    assert unavailable[0].row_id == tracks[0].row_id


def test_find_duplicates_detects_extra_occurrences(
    playlist_service: PlaylistService,
    sync_service: SyncService,
) -> None:
    sync_service.pull_all()
    dupes = playlist_service.find_duplicates("PL_FOCUS_DEEP")
    assert len(dupes) == 1
    assert dupes[0].video_id == "vid_102"


def test_liked_playlist_membership_tracks_unassigned_and_updates_on_copy(
    playlist_service: PlaylistService,
    sync_service: SyncService,
) -> None:
    sync_service.pull_all()
    liked_tracks = playlist_service.list_tracks("LM")
    memberships = playlist_service.get_other_playlist_memberships(exclude_playlist_id="LM")

    # In demo data, vid_004 ("Nightcall") is in PL_DRIVE_NIGHT; the other 4 Liked tracks are not
    assert memberships.get("vid_004") == ["Нічна дорога"]
    unassigned = [t for t in liked_tracks if not memberships.get(t.video_id)]
    assert len(unassigned) == 4

    # Staging a copy from Liked into PL_FOCUS_DEEP updates membership immediately
    target = unassigned[0]
    playlist_service.stage_copy_tracks("LM", "PL_FOCUS_DEEP", [target.row_id])
    updated_memberships = playlist_service.get_other_playlist_memberships(exclude_playlist_id="LM")
    assert "Deep Focus & Coding" in updated_memberships[target.video_id]


def test_stage_add_catalog_tracks_and_statistics(
    playlist_service: PlaylistService,
    sync_service: SyncService,
) -> None:
    from ytm_manager.domain.models import CatalogTrack

    sync_service.pull_all()
    existing_drive = playlist_service.list_tracks("PL_DRIVE_NIGHT")

    new_tracks = [
        CatalogTrack(
            video_id=existing_drive[0].video_id,  # duplicate!
            title=existing_drive[0].title,
            artists=existing_drive[0].artists,
            duration="4:18",
            duration_seconds=258,
        ),
        CatalogTrack(
            video_id="vid_new_catalog_1",
            title="Starlight",
            artists="Muse",
            album="Black Holes",
            duration="4:00",
            duration_seconds=240,
        ),
    ]
    ops = playlist_service.stage_add_catalog_tracks(
        "PL_DRIVE_NIGHT",
        new_tracks,
        skip_duplicates=True,
    )
    assert len(ops) == 1
    assert ops[0].video_id == "vid_new_catalog_1"

    pl_stats = playlist_service.compute_playlist_stats("PL_FOCUS_DEEP")
    assert pl_stats.track_count == 8
    assert pl_stats.duplicate_count == 1
    assert pl_stats.total_duration_seconds > 0
    assert pl_stats.unique_artists >= 4
    assert pl_stats.longest_track is not None

    lib_stats = playlist_service.compute_library_stats()
    assert lib_stats.playlist_count == 4
    assert lib_stats.total_tracks > lib_stats.unique_tracks
    assert lib_stats.total_duration_seconds > pl_stats.total_duration_seconds
    assert len(lib_stats.playlist_breakdown) == 4
