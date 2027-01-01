"""Business logic for staging playlist mutations locally before server sync."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Iterable

from ytm_manager.domain.exceptions import YtmManagerError
from ytm_manager.domain.models import (
    CatalogTrack,
    GlobalSearchHit,
    LibraryStats,
    OperationStatus,
    OperationType,
    Playlist,
    PlaylistStats,
    PlaylistTrack,
    SyncOperation,
    SyncSummary,
    TrackSyncState,
    utc_now,
)
from ytm_manager.domain.ru_filter import split_artists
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

    def find_unavailable_tracks(self, playlist_id: str) -> list[PlaylistTrack]:
        """Return tracks marked unavailable by YouTube Music (excluding pending removals)."""
        return [
            t
            for t in self._repo.list_tracks(playlist_id)
            if not t.is_available and t.sync_state != TrackSyncState.PENDING_REMOVE
        ]

    def get_top_artists(self, playlist_id: str) -> list[tuple[str, int]]:
        """Return (artist_display_name, track_count) sorted by count descending."""
        counts: Counter[str] = Counter()
        display_names: dict[str, str] = {}
        for track in self._repo.list_tracks(playlist_id):
            if track.sync_state == TrackSyncState.PENDING_REMOVE:
                continue
            raw_parts = [p.strip() for p in track.artists.split(",") if p.strip()]
            seen_in_track: set[str] = set()
            for part in raw_parts:
                norm = part.lower()
                if norm in seen_in_track:
                    continue
                seen_in_track.add(norm)
                counts[norm] += 1
                display_names.setdefault(norm, part)
        ranked = sorted(counts.items(), key=lambda kv: (-kv[1], display_names[kv[0]].lower()))
        return [(display_names[norm], cnt) for norm, cnt in ranked]

    def search_all_tracks(self, query: str, limit: int = 400) -> list[GlobalSearchHit]:
        """Search cached tracks across all playlists."""
        return self._repo.search_all_tracks(query, limit=limit)

    def count_existing_in_target(
        self,
        source_playlist_id: str,
        target_playlist_id: str,
        row_ids: Iterable[str],
    ) -> int:
        """Count how many selected source tracks already exist in target_playlist_id."""
        existing = self._repo.get_active_video_ids(target_playlist_id)
        count = 0
        for rid in row_ids:
            track = self._repo.get_track(rid)
            if track and track.playlist_id == source_playlist_id and track.video_id in existing:
                count += 1
        return count

    @staticmethod
    def track_matches_artist(track: PlaylistTrack, artist_name: str) -> bool:
        """Check whether a track includes the given artist (case-insensitive token match)."""
        target = " ".join(artist_name.strip().lower().split())
        if not target:
            return False
        return target in split_artists(track.artists) or target == track.artists.strip().lower()

    # ------------------------------------------------------------------
    # Local Staging Mutations
    # ------------------------------------------------------------------

    def stage_remove_tracks(
        self,
        playlist_id: str,
        row_ids: Iterable[str],
    ) -> list[SyncOperation]:
        """Stage tracks for removal from a playlist (or unlike for Liked Songs 'LM')."""
        playlist = self._require_playlist(playlist_id)
        is_liked = playlist_id == "LM"
        if not playlist.is_editable and not is_liked:
            raise YtmManagerError(
                f"Плейлист «{playlist.title}» доступний лише для читання та копіювання треків."
            )

        op_type = OperationType.UNLIKE_TRACK if is_liked else OperationType.REMOVE_TRACK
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
                op_type=op_type,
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

        logger.info("Staged %d %s operations in playlist %s", len(staged_ops), op_type, playlist_id)
        return staged_ops

    def stage_copy_tracks(
        self,
        source_playlist_id: str,
        target_playlist_id: str,
        row_ids: Iterable[str],
        skip_duplicates: bool = False,
    ) -> list[SyncOperation]:
        """Stage tracks to be copied into another playlist."""
        source = self._require_playlist(source_playlist_id)
        target = self._require_playlist(target_playlist_id)
        if not target.is_editable:
            raise YtmManagerError(f"У плейлист «{target.title}» не можна додавати треки напряму.")

        existing_target = self._repo.list_tracks(target_playlist_id)
        existing_video_ids = (
            self._repo.get_active_video_ids(target_playlist_id) if skip_duplicates else set()
        )
        next_pos = len(existing_target)
        staged_ops: list[SyncOperation] = []

        for row_id in row_ids:
            track = self._repo.get_track(row_id)
            if track is None or track.playlist_id != source_playlist_id:
                continue
            if skip_duplicates and track.video_id in existing_video_ids:
                continue
            if skip_duplicates:
                existing_video_ids.add(track.video_id)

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
                thumbnail_url=track.thumbnail_url,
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
            "Staged %d track copies from %s -> %s (skip_duplicates=%s)",
            len(staged_ops),
            source_playlist_id,
            target_playlist_id,
            skip_duplicates,
        )
        return staged_ops

    def stage_move_tracks(
        self,
        source_playlist_id: str,
        target_playlist_id: str,
        row_ids: Iterable[str],
        skip_duplicates: bool = False,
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
        existing_video_ids = (
            self._repo.get_active_video_ids(target_playlist_id) if skip_duplicates else set()
        )
        next_pos = len(existing_target)
        staged_ops: list[SyncOperation] = []

        for row_id in row_ids:
            track = self._repo.get_track(row_id)
            if track is None or track.playlist_id != source_playlist_id:
                continue
            if track.sync_state in (TrackSyncState.PENDING_REMOVE, TrackSyncState.SYNCING):
                continue

            # If already in target and skip_duplicates is on, remove from source without duplicating
            if skip_duplicates and track.video_id in existing_video_ids:
                staged_ops.extend(self.stage_remove_tracks(source_playlist_id, [track.row_id]))
                continue
            if skip_duplicates:
                existing_video_ids.add(track.video_id)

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
                    thumbnail_url=track.thumbnail_url,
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
                thumbnail_url=track.thumbnail_url,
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

        if (
            op.op_type in (OperationType.REMOVE_TRACK, OperationType.UNLIKE_TRACK)
            and op.source_row_id
        ):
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

            if (
                op.op_type in (OperationType.REMOVE_TRACK, OperationType.UNLIKE_TRACK)
                and op.source_row_id
            ):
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

    def stage_add_catalog_tracks(
        self,
        target_playlist_id: str,
        catalog_tracks: Iterable[CatalogTrack],
        *,
        source_label: str = "YouTube Music",
        skip_duplicates: bool = True,
    ) -> list[SyncOperation]:
        """Stage online catalog or imported backup tracks for addition into an editable playlist."""
        target = self._require_playlist(target_playlist_id)
        if not target.is_editable:
            raise YtmManagerError(f"У плейлист «{target.title}» не можна додавати треки напряму.")

        existing_target = self._repo.list_tracks(target_playlist_id)
        existing_video_ids = (
            self._repo.get_active_video_ids(target_playlist_id) if skip_duplicates else set()
        )
        next_pos = len(existing_target)
        staged_ops: list[SyncOperation] = []

        for item in catalog_tracks:
            vid = item.video_id.strip()
            if not vid:
                continue
            if skip_duplicates and vid in existing_video_ids:
                continue
            if skip_duplicates:
                existing_video_ids.add(vid)

            target_row_id = PlaylistTrack.build_row_id(target_playlist_id, vid)
            staged_track = PlaylistTrack(
                row_id=target_row_id,
                playlist_id=target_playlist_id,
                video_id=vid,
                set_video_id=None,
                position=next_pos,
                title=item.title or vid,
                artists=item.artists,
                album=item.album,
                duration=item.duration,
                duration_seconds=item.duration_seconds,
                thumbnail_url=item.thumbnail_url,
                is_available=True,
                sync_state=TrackSyncState.PENDING_ADD,
                updated_at=utc_now(),
            )
            next_pos += 1

            op = SyncOperation(
                op_id=SyncOperation.new_id(),
                op_type=OperationType.ADD_TRACK,
                status=OperationStatus.PENDING,
                source_playlist_id=target.playlist_id,
                source_playlist_title=source_label,
                target_playlist_id=target.playlist_id,
                target_playlist_title=target.title,
                target_row_id=target_row_id,
                video_id=vid,
                track_title=staged_track.title,
                track_artists=staged_track.artists,
            )
            self._repo.upsert_track(staged_track)
            self._repo.add_operation(op)
            staged_ops.append(op)

        logger.info(
            "Staged %d catalog/import tracks -> %s (skip_duplicates=%s)",
            len(staged_ops),
            target_playlist_id,
            skip_duplicates,
        )
        return staged_ops

    def compute_playlist_stats(self, playlist_id: str) -> PlaylistStats:
        """Compute factual duration, artist, duplicate, and availability stats for a playlist."""
        playlist = self._require_playlist(playlist_id)
        tracks = [
            t
            for t in self._repo.list_tracks(playlist_id)
            if t.sync_state != TrackSyncState.PENDING_REMOVE
        ]
        total_secs = sum(max(0, t.duration_seconds) for t in tracks)
        avg_secs = total_secs // len(tracks) if tracks else 0
        artist_counts = self.get_top_artists(playlist_id)
        dupes = self.find_duplicates(playlist_id)
        unavail = sum(1 for t in tracks if not t.is_available)
        longest = max(tracks, key=lambda t: t.duration_seconds, default=None)
        if longest is not None and longest.duration_seconds <= 0:
            longest = None

        return PlaylistStats(
            playlist_id=playlist.playlist_id,
            playlist_title=playlist.title,
            track_count=len(tracks),
            total_duration_seconds=total_secs,
            avg_duration_seconds=avg_secs,
            unique_artists=len(artist_counts),
            duplicate_count=len(dupes),
            unavailable_count=unavail,
            top_artists=artist_counts[:10],
            longest_track=longest,
        )

    def compute_library_stats(self) -> LibraryStats:
        """Compute aggregate statistics across all cached playlists."""
        playlists = self._repo.list_playlists()
        total_tracks = 0
        unique_vids: set[str] = set()
        total_secs = 0
        artist_counts: dict[str, int] = {}
        display_names: dict[str, str] = {}
        breakdown: list[tuple[str, int, int]] = []

        for pl in playlists:
            tracks = [
                t
                for t in self._repo.list_tracks(pl.playlist_id)
                if t.sync_state != TrackSyncState.PENDING_REMOVE
            ]
            pl_secs = sum(max(0, t.duration_seconds) for t in tracks)
            total_tracks += len(tracks)
            total_secs += pl_secs
            breakdown.append((pl.title, len(tracks), pl_secs))

            for t in tracks:
                unique_vids.add(t.video_id)
                for raw_part in t.artists.split(","):
                    clean = raw_part.strip()
                    if not clean:
                        continue
                    key = clean.lower()
                    display_names.setdefault(key, clean)
                    artist_counts[key] = artist_counts.get(key, 0) + 1

        top_artists = [
            (display_names[k], cnt)
            for k, cnt in sorted(
                artist_counts.items(),
                key=lambda kv: (-kv[1], display_names[kv[0]].lower()),
            )[:10]
        ]
        breakdown.sort(key=lambda item: (-item[1], item[0].lower()))

        return LibraryStats(
            playlist_count=len(playlists),
            total_tracks=total_tracks,
            unique_tracks=len(unique_vids),
            total_duration_seconds=total_secs,
            unique_artists=len(artist_counts),
            top_artists=top_artists,
            playlist_breakdown=breakdown,
        )

    def _require_playlist(self, playlist_id: str) -> Playlist:
        playlist = self._repo.get_playlist(playlist_id)
        if playlist is None:
            raise YtmManagerError(f"Плейлист {playlist_id} не знайдено у локальному кеші.")
        return playlist
