"""Business logic for staging playlist mutations locally before server sync."""

from __future__ import annotations

import logging
from collections.abc import Iterable

from ytm_manager.domain.exceptions import YtmManagerError
from ytm_manager.domain.models import (
    OperationStatus,
    OperationType,
    Playlist,
    PlaylistTrack,
    SyncOperation,
    SyncSummary,
    TrackSyncState,
    utc_now,
)
from ytm_manager.infrastructure.storage.repository import PlaylistRepository

logger = logging.getLogger(__name__)


class PlaylistService:
    """Manages local playlist edits by writing deterministic operations to the outbox."""

    def __init__(self, repository: PlaylistRepository) -> None:
        self._repo = repository

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def list_playlists(self) -> list[Playlist]:
        return self._repo.list_playlists()

    def get_playlist(self, playlist_id: str) -> Playlist | None:
        return self._repo.get_playlist(playlist_id)

    def list_tracks(self, playlist_id: str) -> list[PlaylistTrack]:
        return self._repo.list_tracks(playlist_id)

    def get_other_playlist_memberships(
        self,
        exclude_playlist_id: str = "LM",
    ) -> dict[str, list[str]]:
        """Return mapping video_id -> names of other playlists containing this track."""
        return self._repo.get_playlist_memberships(exclude_playlist_id=exclude_playlist_id)

    def list_operations(
        self,
        statuses: Iterable[OperationStatus] | None = None,
        limit: int = 300,
    ) -> list[SyncOperation]:
        return self._repo.list_operations(statuses=statuses, limit=limit)

    def get_sync_summary(self) -> SyncSummary:
        return self._repo.get_sync_summary()

    def find_duplicates(self, playlist_id: str) -> list[PlaylistTrack]:
        """Return duplicate track occurrences (keeping the first occurrence of each video_id)."""
        tracks = self._repo.list_tracks(playlist_id)
        seen: set[str] = set()
        duplicates: list[PlaylistTrack] = []
        for track in tracks:
            if track.sync_state == TrackSyncState.PENDING_REMOVE:
                continue
            if track.video_id in seen:
                duplicates.append(track)
            else:
                seen.add(track.video_id)
        return duplicates

    # ------------------------------------------------------------------
    # Local Staging Mutations
    # ------------------------------------------------------------------

    def stage_remove_tracks(
        self,
        playlist_id: str,
        row_ids: Iterable[str],
    ) -> list[SyncOperation]:
        """Stage one or more tracks for deletion from a playlist."""
        playlist = self._require_playlist(playlist_id)
        if not playlist.is_editable:
            raise YtmManagerError(
                f"Плейлист «{playlist.title}» доступний лише для читання та копіювання треків."
            )

        staged_ops: list[SyncOperation] = []
        for row_id in row_ids:
            track = self._repo.get_track(row_id)
            if track is None or track.playlist_id != playlist_id:
                continue

            # If this track was only staged locally (never pushed), simply cancel its pending add
            if track.sync_state == TrackSyncState.PENDING_ADD:
                for op in self._repo.find_active_ops_for_row(row_id):
                    self.discard_operation(op.op_id)
                continue

            if track.sync_state in (TrackSyncState.PENDING_REMOVE, TrackSyncState.SYNCING):
                continue

            op = SyncOperation(
                op_id=SyncOperation.new_id(),
                op_type=OperationType.REMOVE_TRACK,
                status=OperationStatus.PENDING,
                source_playlist_id=playlist.playlist_id,
                source_playlist_title=playlist.title,
                source_row_id=track.row_id,
                video_id=track.video_id,
                set_video_id=track.set_video_id,
                track_title=track.title,
                track_artists=track.artists,
            )
            self._repo.update_track_state(track.row_id, TrackSyncState.PENDING_REMOVE)
            self._repo.add_operation(op)
            staged_ops.append(op)

        logger.info("Staged %d track removals in playlist %s", len(staged_ops), playlist_id)
        return staged_ops

    def stage_copy_tracks(
        self,
        source_playlist_id: str,
        target_playlist_id: str,
        row_ids: Iterable[str],
    ) -> list[SyncOperation]:
        """Stage tracks to be copied into another playlist."""
        source = self._require_playlist(source_playlist_id)
        target = self._require_playlist(target_playlist_id)
        if not target.is_editable:
            raise YtmManagerError(f"У плейлист «{target.title}» не можна додавати треки напряму.")

        existing_target = self._repo.list_tracks(target_playlist_id)
        next_pos = len(existing_target)
        staged_ops: list[SyncOperation] = []

        for row_id in row_ids:
            track = self._repo.get_track(row_id)
            if track is None or track.playlist_id != source_playlist_id:
                continue

            target_row_id = PlaylistTrack.build_row_id(target_playlist_id, track.video_id)
            staged_track = PlaylistTrack(
                row_id=target_row_id,
                playlist_id=target_playlist_id,
                video_id=track.video_id,
                set_video_id=None,
                position=next_pos,
                title=track.title,
                artists=track.artists,
                album=track.album,
                duration=track.duration,
                duration_seconds=track.duration_seconds,
                is_available=track.is_available,
                sync_state=TrackSyncState.PENDING_ADD,
                updated_at=utc_now(),
            )
            next_pos += 1

            op = SyncOperation(
                op_id=SyncOperation.new_id(),
                op_type=OperationType.ADD_TRACK,
                status=OperationStatus.PENDING,
                source_playlist_id=source.playlist_id,
                source_playlist_title=source.title,
                target_playlist_id=target.playlist_id,
                target_playlist_title=target.title,
                source_row_id=track.row_id,
                target_row_id=target_row_id,
                video_id=track.video_id,
                track_title=track.title,
                track_artists=track.artists,
            )
            self._repo.upsert_track(staged_track)
            self._repo.add_operation(op)
            staged_ops.append(op)

        logger.info(
            "Staged %d track copies from %s -> %s",
            len(staged_ops),
            source_playlist_id,
            target_playlist_id,
        )
        return staged_ops

    def stage_move_tracks(
        self,
        source_playlist_id: str,
        target_playlist_id: str,
        row_ids: Iterable[str],
    ) -> list[SyncOperation]:
        """Stage atomic track moves: add to target playlist, then remove from source."""
        if source_playlist_id == target_playlist_id:
            raise YtmManagerError("Вихідний та цільовий плейлисти мають відрізнятися.")

        source = self._require_playlist(source_playlist_id)
        target = self._require_playlist(target_playlist_id)

        if not source.is_editable:
            raise YtmManagerError(
                f"З плейлиста «{source.title}» не можна переміщати (видаляти) треки — "
                "скористайтесь копіюванням."
            )
        if not target.is_editable:
            raise YtmManagerError(f"У плейлист «{target.title}» не можна додавати треки.")

        existing_target = self._repo.list_tracks(target_playlist_id)
        next_pos = len(existing_target)
        staged_ops: list[SyncOperation] = []

        for row_id in row_ids:
            track = self._repo.get_track(row_id)
            if track is None or track.playlist_id != source_playlist_id:
                continue
            if track.sync_state in (TrackSyncState.PENDING_REMOVE, TrackSyncState.SYNCING):
                continue

            # If track wasn't pushed to source yet, re-route it cleanly as copy + discard
            if track.sync_state == TrackSyncState.PENDING_ADD:
                for active_op in self._repo.find_active_ops_for_row(row_id):
                    self.discard_operation(active_op.op_id)
                copied = self.stage_copy_tracks(source_playlist_id, target_playlist_id, [])
                # Insert directly as ADD_TRACK into target
                target_row_id = PlaylistTrack.build_row_id(target_playlist_id, track.video_id)
                staged_track = PlaylistTrack(
                    row_id=target_row_id,
                    playlist_id=target_playlist_id,
                    video_id=track.video_id,
                    position=next_pos,
                    title=track.title,
                    artists=track.artists,
                    album=track.album,
                    duration=track.duration,
                    duration_seconds=track.duration_seconds,
                    is_available=track.is_available,
                    sync_state=TrackSyncState.PENDING_ADD,
                )
                next_pos += 1
                op = SyncOperation(
                    op_id=SyncOperation.new_id(),
                    op_type=OperationType.ADD_TRACK,
                    status=OperationStatus.PENDING,
                    source_playlist_id=source.playlist_id,
                    source_playlist_title=source.title,
                    target_playlist_id=target.playlist_id,
                    target_playlist_title=target.title,
                    target_row_id=target_row_id,
                    video_id=track.video_id,
                    track_title=track.title,
                    track_artists=track.artists,
                )
                self._repo.upsert_track(staged_track)
                self._repo.add_operation(op)
                staged_ops.append(op)
                del copied
                continue

            target_row_id = PlaylistTrack.build_row_id(target_playlist_id, track.video_id)
            staged_track = PlaylistTrack(
                row_id=target_row_id,
                playlist_id=target_playlist_id,
                video_id=track.video_id,
                set_video_id=None,
                position=next_pos,
                title=track.title,
                artists=track.artists,
                album=track.album,
                duration=track.duration,
                duration_seconds=track.duration_seconds,
                is_available=track.is_available,
                sync_state=TrackSyncState.PENDING_ADD,
                updated_at=utc_now(),
            )
            next_pos += 1

            op = SyncOperation(
                op_id=SyncOperation.new_id(),
                op_type=OperationType.MOVE_TRACK,
                status=OperationStatus.PENDING,
                source_playlist_id=source.playlist_id,
                source_playlist_title=source.title,
                target_playlist_id=target.playlist_id,
                target_playlist_title=target.title,
                source_row_id=track.row_id,
                target_row_id=target_row_id,
                video_id=track.video_id,
                set_video_id=track.set_video_id,
                track_title=track.title,
                track_artists=track.artists,
            )
            self._repo.update_track_state(track.row_id, TrackSyncState.PENDING_REMOVE)
            self._repo.upsert_track(staged_track)
            self._repo.add_operation(op)
            staged_ops.append(op)

        logger.info(
            "Staged %d track moves from %s -> %s",
            len(staged_ops),
            source_playlist_id,
            target_playlist_id,
        )
        return staged_ops

    # ------------------------------------------------------------------
    # Undo / Discard / Retry
    # ------------------------------------------------------------------

    def discard_operation(self, op_id: str) -> bool:
        """Cancel a pending or failed local operation and revert local track UI state."""
        op = self._repo.get_operation(op_id)
        if op is None or op.status not in (OperationStatus.PENDING, OperationStatus.FAILED):
            return False

        if op.op_type == OperationType.REMOVE_TRACK and op.source_row_id:
            if self._repo.get_track(op.source_row_id):
                self._repo.update_track_state(op.source_row_id, TrackSyncState.SYNCED, None)

        elif op.op_type == OperationType.ADD_TRACK and op.target_row_id:
            self._repo.delete_track(op.target_row_id)

        elif op.op_type == OperationType.MOVE_TRACK:
            if op.source_row_id and self._repo.get_track(op.source_row_id):
                self._repo.update_track_state(op.source_row_id, TrackSyncState.SYNCED, None)
            if not op.add_completed and op.target_row_id:
                self._repo.delete_track(op.target_row_id)

        op.status = OperationStatus.DISCARDED
        op.error_message = None
        self._repo.update_operation(op)
        return True

    def discard_operations_for_rows(self, row_ids: Iterable[str]) -> int:
        """Revert local staged operations attached to the selected track rows."""
        discarded_ids: set[str] = set()
        for row_id in row_ids:
            for op in self._repo.find_active_ops_for_row(row_id):
                if op.op_id not in discarded_ids and self.discard_operation(op.op_id):
                    discarded_ids.add(op.op_id)
        return len(discarded_ids)

    def discard_all_pending(self) -> int:
        """Cancel all pending and failed operations."""
        ops = self._repo.list_operations(
            statuses=[OperationStatus.PENDING, OperationStatus.FAILED],
            limit=5000,
        )
        count = 0
        for op in ops:
            if self.discard_operation(op.op_id):
                count += 1
        return count

    def retry_failed_operations(self, op_ids: Iterable[str] | None = None) -> int:
        """Re-queue failed operations back to PENDING for the next push."""
        if op_ids is not None:
            ops = [op for oid in op_ids if (op := self._repo.get_operation(oid)) is not None]
        else:
            ops = self._repo.list_operations(statuses=[OperationStatus.FAILED], limit=5000)

        requeued = 0
        for op in ops:
            if op.status != OperationStatus.FAILED:
                continue
            op.status = OperationStatus.PENDING
            op.error_message = None
            self._repo.update_operation(op)

            if op.op_type == OperationType.REMOVE_TRACK and op.source_row_id:
                self._repo.update_track_state(op.source_row_id, TrackSyncState.PENDING_REMOVE, None)
            elif op.op_type == OperationType.ADD_TRACK and op.target_row_id:
                self._repo.update_track_state(op.target_row_id, TrackSyncState.PENDING_ADD, None)
            elif op.op_type == OperationType.MOVE_TRACK:
                if op.source_row_id and self._repo.get_track(op.source_row_id):
                    self._repo.update_track_state(
                        op.source_row_id, TrackSyncState.PENDING_REMOVE, None
                    )
                if (
                    not op.add_completed
                    and op.target_row_id
                    and self._repo.get_track(op.target_row_id)
                ):
                    self._repo.update_track_state(
                        op.target_row_id, TrackSyncState.PENDING_ADD, None
                    )
            requeued += 1
        return requeued

    def clear_accepted_history(self) -> int:
        return self._repo.clear_accepted_history()

    def _require_playlist(self, playlist_id: str) -> Playlist:
        playlist = self._repo.get_playlist(playlist_id)
        if playlist is None:
            raise YtmManagerError(f"Плейлист {playlist_id} не знайдено у локальному кеші.")
        return playlist
