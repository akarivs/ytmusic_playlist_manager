"""Synchronization engine reconciling local outbox mutations with YouTube Music."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from ytm_manager.domain.exceptions import ProviderError, SessionExpiredError
from ytm_manager.domain.models import (
    OperationStatus,
    OperationType,
    Playlist,
    PlaylistSortMode,
    PlaylistTrack,
    SyncOperation,
    TrackSyncState,
    utc_now,
)
from ytm_manager.infrastructure.storage.repository import PlaylistRepository
from ytm_manager.infrastructure.youtube.protocol import MusicProvider

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int, str], None]


@dataclass(frozen=True)
class PushReport:
    """Result summary of pushing queued local operations to the server."""

    total: int = 0
    accepted: int = 0
    failed: int = 0
    session_expired: bool = False


class SyncService:
    """Handles full/partial library pull and transactional batch push to YouTube Music."""

    BATCH_SIZE = 20

    def __init__(self, repository: PlaylistRepository, provider: MusicProvider) -> None:
        self._repo = repository
        self._provider = provider

    @property
    def provider(self) -> MusicProvider:
        return self._provider

    # ------------------------------------------------------------------
    # Pull (Server -> Local SQLite Cache)
    # ------------------------------------------------------------------

    def pull_library_playlists(self) -> list[Playlist]:
        """Fetch playlist metadata list from the server and update local cache."""
        playlists = self._provider.get_library_playlists()
        self._repo.upsert_playlists(playlists, prune_missing=True)
        logger.info("Pulled %d playlists from %s", len(playlists), self._provider.provider_name)
        return self._repo.list_playlists()

    def pull_playlist(self, playlist_id: str) -> list[PlaylistTrack]:
        """Fetch all tracks for a single playlist and reconcile with local pending ops."""
        playlist, tracks = self._provider.get_playlist_tracks(playlist_id)
        now = utc_now()
        playlist.last_synced_at = now
        self._repo.upsert_playlists([playlist], prune_missing=False)
        self._repo.reconcile_server_tracks(playlist_id, tracks, synced_at=now)
        logger.info("Pulled %d tracks for playlist %s", len(tracks), playlist_id)
        return self._repo.list_tracks(playlist_id)

    def pull_all(self, progress_cb: ProgressCallback | None = None) -> list[Playlist]:
        """Download all playlists and their complete track lists from the server."""
        if progress_cb:
            progress_cb(0, 1, "Отримання списку плейлистів…")
        playlists = self.pull_library_playlists()
        total = max(len(playlists), 1)
        for idx, playlist in enumerate(playlists, start=1):
            if progress_cb:
                progress_cb(
                    idx,
                    total,
                    f"Завантаження «{playlist.title}» ({idx}/{len(playlists)})…",
                )
            self.pull_playlist(playlist.playlist_id)
        return self._repo.list_playlists()

    def create_playlist(
        self,
        title: str,
        description: str = "",
        privacy: str = "PRIVATE",
    ) -> Playlist:
        """Create a new playlist immediately on YouTube Music and record confirmation."""
        clean_title = title.strip()
        if not clean_title:
            raise ProviderError("Назва плейлиста не може бути порожньою.")

        created = self._provider.create_playlist(
            title=clean_title,
            description=description.strip(),
            privacy=privacy,
        )
        now = utc_now()
        created.last_synced_at = now
        self._repo.upsert_playlists([created], prune_missing=False)

        op = SyncOperation(
            op_id=SyncOperation.new_id(),
            op_type=OperationType.CREATE_PLAYLIST,
            status=OperationStatus.ACCEPTED,
            source_playlist_id=created.playlist_id,
            source_playlist_title=created.title,
            video_id="",
            track_title=f"Плейлист «{created.title}»",
            created_at=now,
            updated_at=now,
            accepted_at=now,
            attempts=1,
            server_message="Створено на сервері",
        )
        self._repo.add_operation(op)
        return created

    def edit_playlist_metadata(
        self,
        playlist_id: str,
        title: str,
        description: str = "",
        privacy: str = "PRIVATE",
    ) -> Playlist:
        """Update playlist title, description, and privacy on YouTube Music."""
        clean_title = title.strip()
        if not clean_title:
            raise ProviderError("Назва плейлиста не може бути порожньою.")

        existing = self._repo.get_playlist(playlist_id)
        updated = self._provider.edit_playlist_metadata(
            playlist_id=playlist_id,
            title=clean_title,
            description=description.strip(),
            privacy=privacy,
        )
        now = utc_now()
        updated.last_synced_at = now
        if existing is not None:
            updated.track_count = existing.track_count
        self._repo.upsert_playlists([updated], prune_missing=False)

        op = SyncOperation(
            op_id=SyncOperation.new_id(),
            op_type=OperationType.EDIT_PLAYLIST,
            status=OperationStatus.ACCEPTED,
            source_playlist_id=playlist_id,
            source_playlist_title=updated.title,
            video_id="",
            track_title=f"Плейлист «{updated.title}»",
            created_at=now,
            updated_at=now,
            accepted_at=now,
            attempts=1,
            server_message="Оновлено метадані на сервері",
        )
        self._repo.add_operation(op)
        return updated

    def delete_playlist(self, playlist_id: str) -> str:
        """Delete a playlist on YouTube Music and remove it from local cache."""
        existing = self._repo.get_playlist(playlist_id)
        title = existing.title if existing else playlist_id
        self._provider.delete_playlist(playlist_id)
        self._repo.delete_playlist(playlist_id)

        now = utc_now()
        op = SyncOperation(
            op_id=SyncOperation.new_id(),
            op_type=OperationType.DELETE_PLAYLIST,
            status=OperationStatus.ACCEPTED,
            source_playlist_id=playlist_id,
            source_playlist_title=title,
            video_id="",
            track_title=f"Плейлист «{title}»",
            created_at=now,
            updated_at=now,
            accepted_at=now,
            attempts=1,
            server_message="Видалено на сервері",
        )
        self._repo.add_operation(op)
        return title

    def sort_playlist_on_server(
        self,
        playlist_id: str,
        sort_mode: PlaylistSortMode,
    ) -> list[PlaylistTrack]:
        """Apply server-side sort order (e.g. date added) and re-pull updated track order."""
        labels = {
            PlaylistSortMode.NEWEST_FIRST: "За датою додавання: спочатку новіші",
            PlaylistSortMode.NEWEST_LAST: "За датою додавання: спочатку старіші",
            PlaylistSortMode.MANUAL: "Ручний порядок",
            PlaylistSortMode.TITLE: "За назвою",
            PlaylistSortMode.ARTIST: "За виконавцем",
            PlaylistSortMode.ALBUM: "За альбомом",
        }
        playlist = self._repo.get_playlist(playlist_id)
        playlist_title = playlist.title if playlist else playlist_id

        self._provider.set_playlist_sort_order(playlist_id, sort_mode)
        tracks = self.pull_playlist(playlist_id)

        now = utc_now()
        label = labels.get(sort_mode, sort_mode.value)
        op = SyncOperation(
            op_id=SyncOperation.new_id(),
            op_type=OperationType.SORT_PLAYLIST,
            status=OperationStatus.ACCEPTED,
            source_playlist_id=playlist_id,
            source_playlist_title=playlist_title,
            video_id="",
            track_title=f"Сортування «{playlist_title}»",
            created_at=now,
            updated_at=now,
            accepted_at=now,
            attempts=1,
            server_message=f"Сервер застосував порядок: {label}",
        )
        self._repo.add_operation(op)
        return tracks

    # ------------------------------------------------------------------
    # Push (Local Outbox -> Server)
    # ------------------------------------------------------------------

    def push_pending(self, progress_cb: ProgressCallback | None = None) -> PushReport:
        """Execute all pending outbox operations against YouTube Music with live status updates."""
        pending_ops = self._repo.list_pending_operations_fifo()
        total = len(pending_ops)
        if total == 0:
            return PushReport()

        accepted = 0
        failed = 0
        processed = 0
        session_expired = False
        affected_playlists: set[str] = set()

        # Group contiguous batchable ops (same type + same playlist) for API efficiency
        batches = self._group_into_batches(pending_ops)

        for batch in batches:
            first = batch[0]
            try:
                if first.op_type == OperationType.ADD_TRACK:
                    a, f = self._execute_add_batch(batch, affected_playlists)
                elif first.op_type == OperationType.REMOVE_TRACK:
                    a, f = self._execute_remove_batch(batch, affected_playlists)
                elif first.op_type == OperationType.UNLIKE_TRACK:
                    a, f = self._execute_unlike_batch(batch, affected_playlists)
                elif first.op_type == OperationType.MOVE_TRACK:
                    a, f = self._execute_move_op(first, affected_playlists)
                else:
                    a, f = 0, 0
            except SessionExpiredError:
                session_expired = True
                failed += len(batch)
                break

            accepted += a
            failed += f
            processed += len(batch)
            if progress_cb:
                msg = (
                    f"Синхронізація змін: {processed}/{total} "
                    f"(підтверджено: {accepted}, помилок: {failed})"
                )
                progress_cb(processed, total, msg)

        # Refresh track counts cleanly for affected playlists where no errors remain
        for pid in affected_playlists:
            pl = self._repo.get_playlist(pid)
            if pl:
                tracks = self._repo.list_tracks(pid)
                synced_count = sum(1 for t in tracks if t.sync_state == TrackSyncState.SYNCED)
                pl.track_count = synced_count
                pl.last_synced_at = utc_now()
                self._repo.upsert_playlists([pl], prune_missing=False)

        logger.info(
            "Push finished: total=%d accepted=%d failed=%d session_expired=%s",
            total,
            accepted,
            failed,
            session_expired,
        )
        return PushReport(
            total=total,
            accepted=accepted,
            failed=failed,
            session_expired=session_expired,
        )

    def _group_into_batches(self, ops: list[SyncOperation]) -> list[list[SyncOperation]]:
        batches: list[list[SyncOperation]] = []
        current: list[SyncOperation] = []

        for op in ops:
            if op.op_type == OperationType.MOVE_TRACK:
                if current:
                    batches.append(current)
                    current = []
                batches.append([op])
                continue

            if not current:
                current = [op]
                continue

            prev = current[0]
            same_group = (
                prev.op_type == op.op_type
                and prev.source_playlist_id == op.source_playlist_id
                and prev.target_playlist_id == op.target_playlist_id
                and len(current) < self.BATCH_SIZE
            )
            if same_group:
                current.append(op)
            else:
                batches.append(current)
                current = [op]

        if current:
            batches.append(current)
        return batches

    def _execute_add_batch(
        self,
        ops: list[SyncOperation],
        affected_playlists: set[str],
    ) -> tuple[int, int]:
        target_pid = ops[0].target_playlist_id or ops[0].source_playlist_id
        affected_playlists.add(target_pid)

        for op in ops:
            op.status = OperationStatus.SYNCING
            op.attempts += 1
            op.error_message = None
            self._repo.update_operation(op)
            if op.target_row_id:
                self._repo.update_track_state(op.target_row_id, TrackSyncState.SYNCING, None)

        try:
            svid_map = self._provider.add_tracks(target_pid, [op.video_id for op in ops])
            now = utc_now()
            for op in ops:
                svid = svid_map.get(op.video_id)
                if op.target_row_id:
                    self._repo.update_track_state(
                        op.target_row_id,
                        TrackSyncState.SYNCED,
                        None,
                        set_video_id=svid,
                    )
                op.status = OperationStatus.ACCEPTED
                op.accepted_at = now
                op.server_message = f"Додано в «{op.target_playlist_title or target_pid}»"
                self._repo.update_operation(op)
            return len(ops), 0
        except Exception as exc:
            err = str(exc)
            logger.error("Failed ADD batch for playlist %s: %s", target_pid, err)
            for op in ops:
                op.status = OperationStatus.FAILED
                op.error_message = err
                self._repo.update_operation(op)
                if op.target_row_id:
                    self._repo.update_track_state(op.target_row_id, TrackSyncState.FAILED, err)
            if isinstance(exc, SessionExpiredError):
                raise
            return 0, len(ops)

    def _execute_remove_batch(
        self,
        ops: list[SyncOperation],
        affected_playlists: set[str],
    ) -> tuple[int, int]:
        source_pid = ops[0].source_playlist_id
        affected_playlists.add(source_pid)

        valid_ops: list[SyncOperation] = []
        failed_count = 0

        for op in ops:
            op.status = OperationStatus.SYNCING
            op.attempts += 1
            op.error_message = None
            self._repo.update_operation(op)
            if op.source_row_id:
                self._repo.update_track_state(op.source_row_id, TrackSyncState.SYNCING, None)

            if not op.set_video_id:
                err = "Відсутній серверний ідентифікатор setVideoId — оновіть плейлист із сервера."
                op.status = OperationStatus.FAILED
                op.error_message = err
                self._repo.update_operation(op)
                if op.source_row_id:
                    self._repo.update_track_state(op.source_row_id, TrackSyncState.FAILED, err)
                failed_count += 1
            else:
                valid_ops.append(op)

        if not valid_ops:
            return 0, failed_count

        try:
            items = [(op.video_id, op.set_video_id or "") for op in valid_ops]
            self._provider.remove_tracks(source_pid, items)
            now = utc_now()
            for op in valid_ops:
                if op.source_row_id:
                    self._repo.delete_track(op.source_row_id)
                op.status = OperationStatus.ACCEPTED
                op.accepted_at = now
                op.server_message = f"Видалено з «{op.source_playlist_title}»"
                self._repo.update_operation(op)
            return len(valid_ops), failed_count
        except Exception as exc:
            err = str(exc)
            logger.error("Failed REMOVE batch for playlist %s: %s", source_pid, err)
            for op in valid_ops:
                op.status = OperationStatus.FAILED
                op.error_message = err
                self._repo.update_operation(op)
                if op.source_row_id:
                    self._repo.update_track_state(op.source_row_id, TrackSyncState.FAILED, err)
            if isinstance(exc, SessionExpiredError):
                raise
            return 0, failed_count + len(valid_ops)

    def _execute_unlike_batch(
        self,
        ops: list[SyncOperation],
        affected_playlists: set[str],
    ) -> tuple[int, int]:
        source_pid = ops[0].source_playlist_id
        affected_playlists.add(source_pid)

        for op in ops:
            op.status = OperationStatus.SYNCING
            op.attempts += 1
            op.error_message = None
            self._repo.update_operation(op)
            if op.source_row_id:
                self._repo.update_track_state(op.source_row_id, TrackSyncState.SYNCING, None)

        try:
            self._provider.unlike_tracks([op.video_id for op in ops])
            now = utc_now()
            for op in ops:
                if op.source_row_id:
                    self._repo.delete_track(op.source_row_id)
                op.status = OperationStatus.ACCEPTED
                op.accepted_at = now
                op.server_message = "Знято лайк на сервері"
                self._repo.update_operation(op)
            return len(ops), 0
        except Exception as exc:
            err = str(exc)
            logger.error("Failed UNLIKE batch: %s", err)
            for op in ops:
                op.status = OperationStatus.FAILED
                op.error_message = err
                self._repo.update_operation(op)
                if op.source_row_id:
                    self._repo.update_track_state(op.source_row_id, TrackSyncState.FAILED, err)
            if isinstance(exc, SessionExpiredError):
                raise
            return 0, len(ops)

    def _execute_move_op(
        self,
        op: SyncOperation,
        affected_playlists: set[str],
    ) -> tuple[int, int]:
        """Idempotent two-phase move: add to target first, then remove from source."""
        source_pid = op.source_playlist_id
        target_pid = op.target_playlist_id
        if not target_pid:
            op.status = OperationStatus.FAILED
            op.error_message = "Не вказано цільовий плейлист."
            self._repo.update_operation(op)
            return 0, 1

        affected_playlists.add(source_pid)
        affected_playlists.add(target_pid)

        op.status = OperationStatus.SYNCING
        op.attempts += 1
        op.error_message = None
        self._repo.update_operation(op)

        if op.source_row_id:
            self._repo.update_track_state(op.source_row_id, TrackSyncState.SYNCING, None)
        if not op.add_completed and op.target_row_id:
            self._repo.update_track_state(op.target_row_id, TrackSyncState.SYNCING, None)

        try:
            # Phase 1: Add to target playlist (skip if already completed in a prior attempt!)
            if not op.add_completed:
                svid_map = self._provider.add_tracks(target_pid, [op.video_id])
                svid = svid_map.get(op.video_id)
                op.add_completed = True
                self._repo.update_operation(op)
                if op.target_row_id:
                    self._repo.update_track_state(
                        op.target_row_id,
                        TrackSyncState.SYNCED,
                        None,
                        set_video_id=svid,
                    )

            # Phase 2: Remove from source playlist
            if not op.set_video_id:
                raise ProviderError(
                    "Трек додано в цільовий плейлист, але не вдалось видалити з вихідного: "
                    "відсутній setVideoId."
                )

            self._provider.remove_tracks(source_pid, [(op.video_id, op.set_video_id)])
            if op.source_row_id:
                self._repo.delete_track(op.source_row_id)

            op.status = OperationStatus.ACCEPTED
            op.accepted_at = utc_now()
            op.server_message = (
                f"Переміщено: «{op.source_playlist_title}» → «{op.target_playlist_title}»"
            )
            self._repo.update_operation(op)
            return 1, 0
        except Exception as exc:
            err = str(exc)
            logger.error("Failed MOVE op %s: %s", op.op_id, err)
            op.status = OperationStatus.FAILED
            op.error_message = err
            self._repo.update_operation(op)
            if op.source_row_id and self._repo.get_track(op.source_row_id):
                self._repo.update_track_state(op.source_row_id, TrackSyncState.FAILED, err)
            if not op.add_completed and op.target_row_id and self._repo.get_track(op.target_row_id):
                self._repo.update_track_state(op.target_row_id, TrackSyncState.FAILED, err)
            if isinstance(exc, SessionExpiredError):
                raise
            return 0, 1
