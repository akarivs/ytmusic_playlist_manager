"""Integration tests for SyncService pull reconciliation, batch push, and idempotent retry."""

from __future__ import annotations

from ytm_manager.domain.exceptions import ProviderError, SessionExpiredError
from ytm_manager.domain.models import (
    OperationStatus,
    OperationType,
    Playlist,
    PlaylistSortMode,
    PlaylistTrack,
    TrackSyncState,
)
from ytm_manager.infrastructure.storage.repository import PlaylistRepository
from ytm_manager.infrastructure.youtube.demo_provider import DemoMusicProvider
from ytm_manager.services.playlist_service import PlaylistService
from ytm_manager.services.sync_service import SyncService


class FlakyRemoveProvider:
    """Wraps DemoMusicProvider and fails remove_tracks once to test idempotent move retry."""

    def __init__(self, inner: DemoMusicProvider) -> None:
        self._inner = inner
        self.fail_next_remove = True
        self.add_calls = 0
        self.remove_calls = 0

    @property
    def provider_name(self) -> str:
        return "FlakyTestProvider"

    def get_library_playlists(self) -> list[Playlist]:
        return self._inner.get_library_playlists()

    def get_playlist_tracks(self, playlist_id: str) -> tuple[Playlist, list[PlaylistTrack]]:
        return self._inner.get_playlist_tracks(playlist_id)

    def add_tracks(self, playlist_id: str, video_ids: list[str]) -> dict[str, str]:
        self.add_calls += 1
        return self._inner.add_tracks(playlist_id, video_ids)

    def remove_tracks(self, playlist_id: str, items: list[tuple[str, str]]) -> str:
        self.remove_calls += 1
        if self.fail_next_remove:
            self.fail_next_remove = False
            raise ProviderError("Simulated transient 503 during remove")
        return self._inner.remove_tracks(playlist_id, items)

    def create_playlist(
        self,
        title: str,
        description: str = "",
        privacy: str = "PRIVATE",
    ) -> Playlist:
        return self._inner.create_playlist(title, description, privacy)

    def unlike_tracks(self, video_ids: list[str]) -> str:
        return self._inner.unlike_tracks(video_ids)

    def edit_playlist_metadata(
        self,
        playlist_id: str,
        title: str,
        description: str = "",
        privacy: str = "PRIVATE",
    ) -> Playlist:
        return self._inner.edit_playlist_metadata(playlist_id, title, description, privacy)

    def delete_playlist(self, playlist_id: str) -> str:
        return self._inner.delete_playlist(playlist_id)

    def set_playlist_sort_order(
        self,
        playlist_id: str,
        sort_mode: PlaylistSortMode,
    ) -> str:
        return self._inner.set_playlist_sort_order(playlist_id, sort_mode)


def test_push_remove_and_move_marks_server_accepted(
    playlist_service: PlaylistService,
    sync_service: SyncService,
) -> None:
    sync_service.pull_all()
    focus_before = playlist_service.list_tracks("PL_FOCUS_DEEP")
    drive_before = playlist_service.list_tracks("PL_DRIVE_NIGHT")

    # Stage 2 removals and 1 move
    playlist_service.stage_remove_tracks(
        "PL_FOCUS_DEEP", [focus_before[0].row_id, focus_before[1].row_id]
    )
    playlist_service.stage_move_tracks("PL_FOCUS_DEEP", "PL_DRIVE_NIGHT", [focus_before[2].row_id])

    report = sync_service.push_pending()
    assert report.total == 3
    assert report.accepted == 3
    assert report.failed == 0

    summary = playlist_service.get_sync_summary()
    assert summary.pending == 0
    assert summary.failed == 0
    assert summary.accepted == 3

    focus_after = playlist_service.list_tracks("PL_FOCUS_DEEP")
    drive_after = playlist_service.list_tracks("PL_DRIVE_NIGHT")
    assert len(focus_after) == len(focus_before) - 3
    assert len(drive_after) == len(drive_before) + 1
    assert all(t.sync_state == TrackSyncState.SYNCED for t in drive_after)

    ops = playlist_service.list_operations(statuses=[OperationStatus.ACCEPTED])
    assert len(ops) == 3
    assert all(op.accepted_at is not None and op.server_message for op in ops)


def test_pull_reconcile_preserves_unpushed_local_changes(
    playlist_service: PlaylistService,
    sync_service: SyncService,
) -> None:
    sync_service.pull_all()
    tracks = playlist_service.list_tracks("PL_FOCUS_DEEP")
    removed_row = tracks[0].row_id

    playlist_service.stage_remove_tracks("PL_FOCUS_DEEP", [removed_row])
    playlist_service.stage_copy_tracks("PL_DRIVE_NIGHT", "PL_FOCUS_DEEP", [
        playlist_service.list_tracks("PL_DRIVE_NIGHT")[0].row_id
    ])

    # Refresh from server BEFORE pushing
    reconciled = playlist_service.list_tracks("PL_FOCUS_DEEP")
    sync_service.pull_playlist("PL_FOCUS_DEEP")
    after_pull = playlist_service.list_tracks("PL_FOCUS_DEEP")

    assert len(after_pull) == len(reconciled)
    by_id = {t.row_id: t for t in after_pull}
    assert by_id[removed_row].sync_state == TrackSyncState.PENDING_REMOVE
    assert sum(1 for t in after_pull if t.sync_state == TrackSyncState.PENDING_ADD) == 1


def test_idempotent_move_retry_does_not_duplicate_target_track(repo: PlaylistRepository) -> None:
    base = DemoMusicProvider(latency_sec=0.0)
    flaky = FlakyRemoveProvider(base)
    pl_svc = PlaylistService(repo)
    sync_svc = SyncService(repo, flaky)

    sync_svc.pull_all()
    src = pl_svc.list_tracks("PL_FOCUS_DEEP")
    dst_initial = len(pl_svc.list_tracks("PL_DRIVE_NIGHT"))

    pl_svc.stage_move_tracks("PL_FOCUS_DEEP", "PL_DRIVE_NIGHT", [src[0].row_id])

    # First push: add succeeds, remove fails -> operation marked FAILED with add_completed=True
    report1 = sync_svc.push_pending()
    assert report1.failed == 1
    assert flaky.add_calls == 1
    assert flaky.remove_calls == 1

    failed_ops = pl_svc.list_operations(statuses=[OperationStatus.FAILED])
    assert len(failed_ops) == 1
    assert failed_ops[0].add_completed is True

    # Retry failed op: add must NOT be called again, only remove!
    requeued = pl_svc.retry_failed_operations()
    assert requeued == 1
    report2 = sync_svc.push_pending()
    assert report2.accepted == 1
    assert report2.failed == 0
    assert flaky.add_calls == 1  # Still 1 -> no duplicate added!
    assert flaky.remove_calls == 2

    # Confirm server has exact expected counts
    _, server_dst = base.get_playlist_tracks("PL_DRIVE_NIGHT")
    assert len(server_dst) == dst_initial + 1


def test_sort_playlist_on_server_reorders_and_logs_acceptance(
    playlist_service: PlaylistService,
    sync_service: SyncService,
) -> None:
    sync_service.pull_all()
    before = [t.video_id for t in playlist_service.list_tracks("PL_DRIVE_NIGHT")]

    sorted_tracks = sync_service.sort_playlist_on_server(
        "PL_DRIVE_NIGHT",
        PlaylistSortMode.NEWEST_FIRST,
    )
    after = [t.video_id for t in sorted_tracks]
    assert after == list(reversed(before))
    assert [t.position for t in sorted_tracks] == list(range(len(sorted_tracks)))

    accepted = playlist_service.list_operations(statuses=[OperationStatus.ACCEPTED])
    assert any(op.op_type == OperationType.SORT_PLAYLIST for op in accepted)


def test_push_unlike_from_liked_songs(
    playlist_service: PlaylistService,
    sync_service: SyncService,
) -> None:
    sync_service.pull_all()
    before = playlist_service.list_tracks("LM")
    playlist_service.stage_remove_tracks("LM", [before[0].row_id, before[1].row_id])

    report = sync_service.push_pending()
    assert report.accepted == 2
    assert report.failed == 0
    assert len(playlist_service.list_tracks("LM")) == len(before) - 2

    accepted = playlist_service.list_operations(statuses=[OperationStatus.ACCEPTED])
    assert sum(1 for op in accepted if op.op_type == OperationType.UNLIKE_TRACK) == 2


def test_edit_and_delete_playlist_metadata(
    playlist_service: PlaylistService,
    sync_service: SyncService,
) -> None:
    sync_service.pull_all()
    updated = sync_service.edit_playlist_metadata(
        "PL_DRIVE_NIGHT",
        title="Night Synthwave",
        description="Updated description",
        privacy="PUBLIC",
    )
    assert updated.title == "Night Synthwave"
    cached = playlist_service.get_playlist("PL_DRIVE_NIGHT")
    assert cached is not None
    assert cached.title == "Night Synthwave"
    assert cached.privacy == "PUBLIC"

    sync_service.delete_playlist("PL_DRIVE_NIGHT")
    assert playlist_service.get_playlist("PL_DRIVE_NIGHT") is None


def test_session_expired_sets_flag_on_push_report(repo: PlaylistRepository) -> None:
    class ExpiredProvider(DemoMusicProvider):
        def remove_tracks(self, playlist_id: str, items: list[tuple[str, str]]) -> str:
            raise SessionExpiredError("HTTP 401 Unauthorized")

    prov = ExpiredProvider(latency_sec=0.0)
    pl_svc = PlaylistService(repo)
    sync_svc = SyncService(repo, prov)
    sync_svc.pull_all()

    tracks = pl_svc.list_tracks("PL_FOCUS_DEEP")
    pl_svc.stage_remove_tracks("PL_FOCUS_DEEP", [tracks[0].row_id])

    report = sync_svc.push_pending()
    assert report.session_expired is True
    assert report.failed == 1


def test_unlike_silent_drop_recovered_by_automatic_retry(repo: PlaylistRepository) -> None:
    """When YouTube silently drops the first unlike (HTTP 200), SyncService retries and verifies."""

    class SilentDropOnceProvider(DemoMusicProvider):
        def __init__(self) -> None:
            super().__init__(latency_sec=0.0)
            self.dropped_once: set[str] = set()
            self.unlike_calls: list[str] = []

        def unlike_tracks(self, video_ids: list[str]) -> str:
            for vid in video_ids:
                self.unlike_calls.append(vid)
                if vid not in self.dropped_once:
                    # Simulate YouTube returning 200 OK while ignoring the mutation
                    self.dropped_once.add(vid)
                else:
                    super().unlike_tracks([vid])
            return "STATUS_SUCCEEDED"

    prov = SilentDropOnceProvider()
    pl_svc = PlaylistService(repo)
    sync_svc = SyncService(repo, prov)
    sync_svc.pull_all()

    before = pl_svc.list_tracks("LM")
    target_vid = before[0].video_id
    pl_svc.stage_remove_tracks("LM", [before[0].row_id])

    report = sync_svc.push_pending()
    assert report.total == 1
    assert report.accepted == 1
    assert report.failed == 0
    assert prov.unlike_calls == [target_vid, target_vid]
    assert all(t.video_id != target_vid for t in pl_svc.list_tracks("LM"))

    accepted = pl_svc.list_operations(statuses=[OperationStatus.ACCEPTED])
    assert len(accepted) == 1
    assert accepted[0].attempts == 2


def test_unlike_persistent_silent_drop_marked_failed_honestly(repo: PlaylistRepository) -> None:
    """If a track remains in LM even after retry, mark FAILED and keep it visible in LM."""

    class AlwaysIgnoreUnlikeProvider(DemoMusicProvider):
        def __init__(self) -> None:
            super().__init__(latency_sec=0.0)
            self.calls = 0

        def unlike_tracks(self, video_ids: list[str]) -> str:
            self.calls += len(video_ids)
            return "STATUS_SUCCEEDED"

    prov = AlwaysIgnoreUnlikeProvider()
    pl_svc = PlaylistService(repo)
    sync_svc = SyncService(repo, prov)
    sync_svc.pull_all()

    before = pl_svc.list_tracks("LM")
    target_vid = before[0].video_id
    pl_svc.stage_remove_tracks("LM", [before[0].row_id])

    report = sync_svc.push_pending()
    assert report.total == 1
    assert report.accepted == 0
    assert report.failed == 1
    assert prov.calls == 2  # Initial attempt + automatic single retry

    # Track must remain visible in LM with FAILED state rather than falsely disappearing
    after = pl_svc.list_tracks("LM")
    assert len(after) == len(before)
    matched = [t for t in after if t.video_id == target_vid]
    assert len(matched) == 1
    assert matched[0].sync_state == TrackSyncState.FAILED

    failed_ops = pl_svc.list_operations(statuses=[OperationStatus.FAILED])
    assert len(failed_ops) == 1
    assert failed_ops[0].error_message is not None


def test_ytmusic_provider_unlike_paces_and_forwards_consistency_token(monkeypatch) -> None:
    """YTMusicProvider paces consecutive unlikes and propagates consistencyTokenJar."""
    from ytm_manager.infrastructure.youtube.client import YTMusicProvider

    class FakeYTMusicClient:
        def __init__(self) -> None:
            self.context: dict = {"client": {}}
            self.calls: list[tuple[str, str, list | None]] = []

        def rate_song(self, video_id: str, rating) -> dict:
            jars = (self.context.get("request") or {}).get("consistencyTokenJars")
            self.calls.append((video_id, str(rating.value), list(jars) if jars else None))
            return {
                "responseContext": {
                    "consistencyTokenJar": {
                        "encryptedTokenJarContents": f"TOKEN_{video_id}",
                    }
                }
            }

    sleeps: list[float] = []
    monkeypatch.setattr("ytm_manager.infrastructure.youtube.client.time.sleep", sleeps.append)

    provider = object.__new__(YTMusicProvider)
    provider._client = FakeYTMusicClient()
    provider._last_unlike_monotonic = 0.0
    provider._lm_like_targets = {"vidA": "vidA", "vidB": "vidB"}
    provider.UNLIKE_REQUEST_DELAY_SECONDS = 1.5

    provider.unlike_tracks(["vidA", "vidB"])

    assert len(provider._client.calls) == 2
    assert provider._client.calls[0] == ("vidA", "INDIFFERENT", None)
    assert provider._client.calls[1] == (
        "vidB",
        "INDIFFERENT",
        [{"encryptedTokenJarContents": "TOKEN_vidA"}],
    )
    assert len(sleeps) == 1
    assert 0 < sleeps[0] <= 1.5


def test_ytmusic_provider_unlike_uses_remapped_like_target_from_vllm() -> None:
    """When VLLM remaps an old liked videoId to a newer ATV, unlike must target the original ID."""
    from ytm_manager.infrastructure.youtube.client import YTMusicProvider

    vllm_raw_page = {
        "contents": [
            {
                "musicResponsiveListItemRenderer": {
                    "playlistItemData": {"videoId": "HDWzlbFJHbs"},
                    "menu": {
                        "menuRenderer": {
                            "topLevelButtons": [
                                {
                                    "likeButtonRenderer": {
                                        "target": {"videoId": "q07dm6lPs2k"},
                                        "likeStatus": "LIKE",
                                    }
                                }
                            ]
                        }
                    },
                }
            }
        ]
    }

    class FakeRemapClient:
        def __init__(self) -> None:
            self.context: dict = {"client": {}}
            self.rated: list[tuple[str, str]] = []

        def _send_request(self, endpoint: str, body: dict) -> dict:
            return vllm_raw_page

        def get_liked_songs(self, limit: int = 5000) -> dict:
            self._send_request("browse", {"browseId": "VLLM"})
            return {"title": "Liked Music", "tracks": [{"videoId": "HDWzlbFJHbs"}]}

        def rate_song(self, video_id: str, rating) -> dict:
            self.rated.append((video_id, str(rating.value)))
            return {}

    provider = object.__new__(YTMusicProvider)
    provider._client = FakeRemapClient()
    provider._last_unlike_monotonic = 0.0
    provider._lm_like_targets = {}
    provider.UNLIKE_REQUEST_DELAY_SECONDS = 0.0

    # Even before calling get_playlist_tracks('LM'), unlike_tracks lazily resolves the remap!
    provider.unlike_tracks(["HDWzlbFJHbs"])
    assert provider._client.rated == [("q07dm6lPs2k", "INDIFFERENT")]


def test_validate_edit_response_parses_unwrapped_and_wrapped_results() -> None:
    """_validate_edit_response must extract setVideoId from ytmusicapi's unwrapped dicts."""
    from ytm_manager.infrastructure.youtube.client import YTMusicProvider

    unwrapped = {
        "status": "STATUS_SUCCEEDED",
        "playlistEditResults": [
            {"videoId": "vid1", "setVideoId": "svid1"},
            None,
        ],
    }
    assert YTMusicProvider._validate_edit_response(unwrapped, "add") == {"vid1": "svid1"}

    wrapped = {
        "status": "STATUS_SUCCEEDED",
        "playlistEditResults": [
            {"playlistEditVideoAddedResultData": {"videoId": "vid2", "setVideoId": "svid2"}},
        ],
    }
    assert YTMusicProvider._validate_edit_response(wrapped, "add") == {"vid2": "svid2"}


def test_remove_auto_resolves_missing_set_video_id_from_server(repo: PlaylistRepository) -> None:
    """If a REMOVE op lacks setVideoId (e.g. legacy local add), SyncService resolves it."""

    class NoSvidAddProvider(DemoMusicProvider):
        def add_tracks(self, playlist_id: str, video_ids: list[str]) -> dict[str, str]:
            super().add_tracks(playlist_id, video_ids)
            return {}  # Simulate server/cache omitting setVideoId on add

    prov = NoSvidAddProvider(latency_sec=0.0)
    pl_svc = PlaylistService(repo)
    sync_svc = SyncService(repo, prov)
    sync_svc.pull_all()

    # Copy a track from LM -> PL_DRIVE_NIGHT (added without returning setVideoId)
    lm_track = pl_svc.list_tracks("LM")[0]
    pl_svc.stage_copy_tracks("LM", "PL_DRIVE_NIGHT", [lm_track.row_id], skip_duplicates=False)
    add_report = sync_svc.push_pending()
    assert add_report.accepted == 1

    # Stage removal of that newly copied track (its local row still has set_video_id=None)
    drive_tracks = pl_svc.list_tracks("PL_DRIVE_NIGHT")
    copied_row = next(t for t in drive_tracks if t.video_id == lm_track.video_id)
    assert copied_row.set_video_id is None
    pl_svc.stage_remove_tracks("PL_DRIVE_NIGHT", [copied_row.row_id])

    # Push MUST automatically pull setVideoId from server and remove the track cleanly
    rem_report = sync_svc.push_pending()
    assert rem_report.accepted == 1
    assert rem_report.failed == 0
    _, server_tracks = prov.get_playlist_tracks("PL_DRIVE_NIGHT")
    assert all(t.video_id != lm_track.video_id for t in server_tracks)
