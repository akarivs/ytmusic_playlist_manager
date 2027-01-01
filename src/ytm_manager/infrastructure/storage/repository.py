"""Thread-safe SQLite repository for playlists, tracks, and the sync outbox."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from ytm_manager.domain.exceptions import StorageError
from ytm_manager.domain.models import (
    GlobalSearchHit,
    OperationStatus,
    OperationType,
    Playlist,
    PlaylistTrack,
    SyncOperation,
    SyncSummary,
    TrackSyncState,
    utc_now,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS playlists (
    playlist_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    track_count INTEGER NOT NULL DEFAULT 0,
    privacy TEXT NOT NULL DEFAULT 'PRIVATE',
    is_editable INTEGER NOT NULL DEFAULT 1,
    last_synced_at TEXT
);

CREATE TABLE IF NOT EXISTS tracks (
    row_id TEXT PRIMARY KEY,
    playlist_id TEXT NOT NULL,
    video_id TEXT NOT NULL,
    set_video_id TEXT,
    position INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL,
    artists TEXT NOT NULL DEFAULT '',
    album TEXT NOT NULL DEFAULT '',
    duration TEXT NOT NULL DEFAULT '',
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    thumbnail_url TEXT NOT NULL DEFAULT '',
    is_available INTEGER NOT NULL DEFAULT 1,
    sync_state TEXT NOT NULL DEFAULT 'synced',
    last_error TEXT,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (playlist_id) REFERENCES playlists(playlist_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_tracks_playlist_pos
    ON tracks (playlist_id, position);

CREATE INDEX IF NOT EXISTS idx_tracks_video_id
    ON tracks (playlist_id, video_id);

CREATE TABLE IF NOT EXISTS sync_operations (
    op_id TEXT PRIMARY KEY,
    op_type TEXT NOT NULL,
    status TEXT NOT NULL,
    source_playlist_id TEXT NOT NULL,
    source_playlist_title TEXT NOT NULL,
    target_playlist_id TEXT,
    target_playlist_title TEXT,
    source_row_id TEXT,
    target_row_id TEXT,
    video_id TEXT NOT NULL,
    set_video_id TEXT,
    track_title TEXT NOT NULL,
    track_artists TEXT NOT NULL DEFAULT '',
    add_completed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    accepted_at TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    server_message TEXT,
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_sync_ops_status
    ON sync_operations (status, created_at);
"""


def _dt_to_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _iso_to_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


class PlaylistRepository:
    """Transactional local store for playlists, tracks, and staged sync operations."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = str(db_path)
        self._lock = threading.RLock()
        try:
            if self._db_path != ":memory:":
                Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(
                self._db_path,
                timeout=15.0,
                check_same_thread=False,
            )
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON;")
            if self._db_path != ":memory:":
                self._conn.execute("PRAGMA journal_mode = WAL;")
            self._conn.executescript(SCHEMA_SQL)
            self._run_migrations()
            self._conn.commit()
        except sqlite3.Error as exc:
            raise StorageError(f"Failed to initialize SQLite database: {exc}") from exc

    def _run_migrations(self) -> None:
        """Apply idempotent schema upgrades for existing user databases."""
        cols = {
            str(row["name"])
            for row in self._conn.execute("PRAGMA table_info(tracks)").fetchall()
        }
        if "thumbnail_url" not in cols:
            self._conn.execute(
                "ALTER TABLE tracks ADD COLUMN thumbnail_url TEXT NOT NULL DEFAULT ''"
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except sqlite3.Error as exc:
                self._conn.rollback()
                raise StorageError(f"Database transaction failed: {exc}") from exc
            except Exception:
                self._conn.rollback()
                raise

    # ------------------------------------------------------------------
    # Playlists
    # ------------------------------------------------------------------

    def upsert_playlists(self, playlists: Iterable[Playlist], prune_missing: bool = False) -> None:
        incoming = list(playlists)
        with self.transaction() as conn:
            for pl in incoming:
                conn.execute(
                    """
                    INSERT INTO playlists (
                        playlist_id, title, description, track_count,
                        privacy, is_editable, last_synced_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(playlist_id) DO UPDATE SET
                        title = excluded.title,
                        description = CASE
                            WHEN excluded.description != '' THEN excluded.description
                            ELSE playlists.description
                        END,
                        track_count = excluded.track_count,
                        privacy = excluded.privacy,
                        is_editable = excluded.is_editable,
                        last_synced_at = COALESCE(excluded.last_synced_at, playlists.last_synced_at)
                    """,
                    (
                        pl.playlist_id,
                        pl.title,
                        pl.description,
                        pl.track_count,
                        pl.privacy,
                        int(pl.is_editable),
                        _dt_to_iso(pl.last_synced_at),
                    ),
                )
            if prune_missing and incoming:
                keep_ids = {pl.playlist_id for pl in incoming}
                placeholders = ",".join("?" for _ in keep_ids)
                conn.execute(
                    f"""
                    DELETE FROM playlists
                    WHERE playlist_id NOT IN ({placeholders})
                      AND playlist_id NOT IN (
                        SELECT source_playlist_id FROM sync_operations
                        WHERE status IN ('pending', 'syncing', 'failed')
                        UNION
                        SELECT target_playlist_id FROM sync_operations
                        WHERE target_playlist_id IS NOT NULL
                          AND status IN ('pending', 'syncing', 'failed')
                      )
                    """,
                    tuple(keep_ids),
                )

    def delete_playlist(self, playlist_id: str) -> None:
        """Delete a playlist and its cached tracks from SQLite."""
        with self.transaction() as conn:
            conn.execute(
                """
                UPDATE sync_operations
                SET status = 'discarded'
                WHERE status IN ('pending', 'failed')
                  AND (source_playlist_id = ? OR target_playlist_id = ?)
                """,
                (playlist_id, playlist_id),
            )
            conn.execute("DELETE FROM playlists WHERE playlist_id = ?", (playlist_id,))

    def get_playlist(self, playlist_id: str) -> Playlist | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM playlists WHERE playlist_id = ?",
                (playlist_id,),
            ).fetchone()
            if not row:
                return None
            counts = self._pending_counts_by_playlist()
            pending, failed = counts.get(playlist_id, (0, 0))
            return self._row_to_playlist(row, pending, failed)

    def list_playlists(self) -> list[Playlist]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM playlists
                ORDER BY CASE WHEN playlist_id = 'LM' THEN 0 ELSE 1 END,
                         LOWER(title) ASC
                """
            ).fetchall()
            counts = self._pending_counts_by_playlist()
            result: list[Playlist] = []
            for row in rows:
                pid = row["playlist_id"]
                pending, failed = counts.get(pid, (0, 0))
                result.append(self._row_to_playlist(row, pending, failed))
            return result

    def _pending_counts_by_playlist(self) -> dict[str, tuple[int, int]]:
        rows = self._conn.execute(
            """
            SELECT playlist_id,
                   SUM(CASE WHEN status IN ('pending', 'syncing') THEN 1 ELSE 0 END) AS p_cnt,
                   SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS f_cnt
            FROM (
                SELECT source_playlist_id AS playlist_id, status FROM sync_operations
                WHERE status IN ('pending', 'syncing', 'failed')
                UNION ALL
                SELECT target_playlist_id AS playlist_id, status FROM sync_operations
                WHERE target_playlist_id IS NOT NULL
                  AND target_playlist_id != source_playlist_id
                  AND status IN ('pending', 'syncing', 'failed')
            )
            GROUP BY playlist_id
            """
        ).fetchall()
        return {row["playlist_id"]: (int(row["p_cnt"]), int(row["f_cnt"])) for row in rows}

    # ------------------------------------------------------------------
    # Tracks
    # ------------------------------------------------------------------

    def list_tracks(self, playlist_id: str) -> list[PlaylistTrack]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM tracks
                WHERE playlist_id = ?
                ORDER BY position ASC, updated_at ASC
                """,
                (playlist_id,),
            ).fetchall()
            return [self._row_to_track(r) for r in rows]

    def get_track(self, row_id: str) -> PlaylistTrack | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tracks WHERE row_id = ?",
                (row_id,),
            ).fetchone()
            return self._row_to_track(row) if row else None

    def get_active_video_ids(self, playlist_id: str) -> set[str]:
        """Return set of video_ids currently in a playlist (excluding pending removals)."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT DISTINCT video_id
                FROM tracks
                WHERE playlist_id = ?
                  AND sync_state != 'pending_remove'
                """,
                (playlist_id,),
            ).fetchall()
            return {str(r["video_id"]) for r in rows}

    def search_all_tracks(self, query: str, limit: int = 400) -> list[GlobalSearchHit]:
        """Search cached tracks across all playlists by title, artist, or album."""
        q = query.strip().lower()
        if not q:
            return []
        like_pattern = f"%{q}%"
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT t.*, p.title AS playlist_title, p.is_editable AS playlist_editable
                FROM tracks t
                JOIN playlists p ON p.playlist_id = t.playlist_id
                WHERE LOWER(t.title) LIKE ?
                   OR LOWER(t.artists) LIKE ?
                   OR LOWER(t.album) LIKE ?
                ORDER BY LOWER(p.title) ASC, t.position ASC
                LIMIT ?
                """,
                (like_pattern, like_pattern, like_pattern, limit),
            ).fetchall()
            return [
                GlobalSearchHit(
                    track=self._row_to_track(r),
                    playlist_title=str(r["playlist_title"]),
                    playlist_editable=bool(r["playlist_editable"]),
                )
                for r in rows
            ]

    def get_playlist_memberships(
        self,
        exclude_playlist_id: str | None = None,
    ) -> dict[str, list[str]]:
        """Map video_id -> sorted list of playlist titles containing that track."""
        with self._lock:
            if exclude_playlist_id is not None:
                rows = self._conn.execute(
                    """
                    SELECT DISTINCT t.video_id, p.title
                    FROM tracks t
                    JOIN playlists p ON p.playlist_id = t.playlist_id
                    WHERE t.playlist_id != ?
                      AND t.sync_state != 'pending_remove'
                    ORDER BY LOWER(p.title) ASC
                    """,
                    (exclude_playlist_id,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT DISTINCT t.video_id, p.title
                    FROM tracks t
                    JOIN playlists p ON p.playlist_id = t.playlist_id
                    WHERE t.sync_state != 'pending_remove'
                    ORDER BY LOWER(p.title) ASC
                    """
                ).fetchall()

            result: dict[str, list[str]] = {}
            for row in rows:
                result.setdefault(str(row["video_id"]), []).append(str(row["title"]))
            return result

    def upsert_track(self, track: PlaylistTrack) -> None:
        with self.transaction() as conn:
            self._insert_or_replace_track(conn, track)

    def delete_track(self, row_id: str) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM tracks WHERE row_id = ?", (row_id,))

    def update_track_state(
        self,
        row_id: str,
        sync_state: TrackSyncState,
        last_error: str | None = None,
        set_video_id: str | None = None,
    ) -> None:
        with self.transaction() as conn:
            if set_video_id is not None:
                conn.execute(
                    """
                    UPDATE tracks
                    SET sync_state = ?, last_error = ?, set_video_id = ?, updated_at = ?
                    WHERE row_id = ?
                    """,
                    (sync_state.value, last_error, set_video_id, _dt_to_iso(utc_now()), row_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE tracks
                    SET sync_state = ?, last_error = ?, updated_at = ?
                    WHERE row_id = ?
                    """,
                    (sync_state.value, last_error, _dt_to_iso(utc_now()), row_id),
                )

    def reconcile_server_tracks(
        self,
        playlist_id: str,
        server_tracks: list[PlaylistTrack],
        synced_at: datetime | None = None,
    ) -> None:
        """Replace server-known tracks while preserving unpushed local mutations."""
        timestamp = synced_at or utc_now()
        with self.transaction() as conn:
            existing_rows = conn.execute(
                "SELECT * FROM tracks WHERE playlist_id = ?",
                (playlist_id,),
            ).fetchall()
            existing_tracks = [self._row_to_track(r) for r in existing_rows]

            # Preserve active local pending/failed operations linked to this playlist
            active_ops = [
                self._row_to_op(r)
                for r in conn.execute(
                    """
                    SELECT * FROM sync_operations
                    WHERE status IN ('pending', 'syncing', 'failed')
                      AND (source_playlist_id = ? OR target_playlist_id = ?)
                    """,
                    (playlist_id, playlist_id),
                ).fetchall()
            ]

            pending_remove_by_row: dict[str, SyncOperation] = {}
            pending_remove_by_svid: dict[str, SyncOperation] = {}
            pending_unlike_by_vid: dict[str, SyncOperation] = {}
            pending_remove_no_svid_by_vid: dict[str, list[SyncOperation]] = {}
            pending_add_row_ids: set[str] = set()

            for op in active_ops:
                if (
                    op.op_type
                    in (
                        OperationType.REMOVE_TRACK,
                        OperationType.UNLIKE_TRACK,
                        OperationType.MOVE_TRACK,
                    )
                    and op.source_playlist_id == playlist_id
                ):
                    if op.source_row_id:
                        pending_remove_by_row[op.source_row_id] = op
                    if op.set_video_id:
                        pending_remove_by_svid[op.set_video_id] = op
                    elif op.op_type in (OperationType.REMOVE_TRACK, OperationType.MOVE_TRACK):
                        pending_remove_no_svid_by_vid.setdefault(op.video_id, []).append(op)
                    if op.op_type == OperationType.UNLIKE_TRACK and op.video_id:
                        pending_unlike_by_vid[op.video_id] = op
                if (
                    op.op_type in (OperationType.ADD_TRACK, OperationType.MOVE_TRACK)
                    and (
                        op.target_playlist_id == playlist_id
                        or (op.target_playlist_id is None and op.source_playlist_id == playlist_id)
                    )
                    and op.target_row_id
                ):
                    pending_add_row_ids.add(op.target_row_id)

            preserved_pending_adds = [
                t
                for t in existing_tracks
                if t.row_id in pending_add_row_ids
                or t.sync_state == TrackSyncState.PENDING_ADD
            ]

            conn.execute("DELETE FROM tracks WHERE playlist_id = ?", (playlist_id,))

            next_pos = 0
            for idx, track in enumerate(server_tracks):
                track.position = idx
                track.updated_at = timestamp
                matched_op = pending_remove_by_row.get(track.row_id)
                if matched_op is None and track.set_video_id:
                    matched_op = pending_remove_by_svid.get(track.set_video_id)
                if (
                    matched_op is None
                    and track.set_video_id
                    and pending_remove_no_svid_by_vid.get(track.video_id)
                ):
                    matched_op = pending_remove_no_svid_by_vid[track.video_id].pop(0)
                    conn.execute(
                        """
                        UPDATE sync_operations
                        SET set_video_id = ?, source_row_id = ?
                        WHERE op_id = ?
                        """,
                        (track.set_video_id, track.row_id, matched_op.op_id),
                    )
                    matched_op.set_video_id = track.set_video_id
                    matched_op.source_row_id = track.row_id
                if matched_op is None and track.video_id in pending_unlike_by_vid:
                    matched_op = pending_unlike_by_vid[track.video_id]
                    if matched_op.source_row_id != track.row_id:
                        conn.execute(
                            "UPDATE sync_operations SET source_row_id = ? WHERE op_id = ?",
                            (track.row_id, matched_op.op_id),
                        )
                        matched_op.source_row_id = track.row_id

                if matched_op is not None:
                    if matched_op.status == OperationStatus.FAILED:
                        track.sync_state = TrackSyncState.FAILED
                        track.last_error = matched_op.error_message
                    elif matched_op.status == OperationStatus.SYNCING:
                        track.sync_state = TrackSyncState.SYNCING
                        track.last_error = None
                    else:
                        track.sync_state = TrackSyncState.PENDING_REMOVE
                        track.last_error = None
                else:
                    track.sync_state = TrackSyncState.SYNCED
                    track.last_error = None

                self._insert_or_replace_track(conn, track)
                next_pos = idx + 1

            for staged in preserved_pending_adds:
                staged.position = next_pos
                next_pos += 1
                self._insert_or_replace_track(conn, staged)

            conn.execute(
                """
                UPDATE playlists
                SET track_count = ?, last_synced_at = ?
                WHERE playlist_id = ?
                """,
                (len(server_tracks), _dt_to_iso(timestamp), playlist_id),
            )

    def _insert_or_replace_track(self, conn: sqlite3.Connection, track: PlaylistTrack) -> None:
        conn.execute(
            """
            INSERT OR REPLACE INTO tracks (
                row_id, playlist_id, video_id, set_video_id, position,
                title, artists, album, duration, duration_seconds,
                thumbnail_url, is_available, sync_state, last_error, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                track.row_id,
                track.playlist_id,
                track.video_id,
                track.set_video_id,
                track.position,
                track.title,
                track.artists,
                track.album,
                track.duration,
                track.duration_seconds,
                track.thumbnail_url,
                int(track.is_available),
                track.sync_state.value,
                track.last_error,
                _dt_to_iso(track.updated_at),
            ),
        )

    # ------------------------------------------------------------------
    # Sync Operations (Outbox & Server Acceptance History)
    # ------------------------------------------------------------------

    def add_operation(self, op: SyncOperation) -> None:
        with self.transaction() as conn:
            self._insert_or_replace_op(conn, op)

    def get_operation(self, op_id: str) -> SyncOperation | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM sync_operations WHERE op_id = ?",
                (op_id,),
            ).fetchone()
            return self._row_to_op(row) if row else None

    def list_operations(
        self,
        statuses: Iterable[OperationStatus] | None = None,
        limit: int = 300,
    ) -> list[SyncOperation]:
        with self._lock:
            if statuses:
                status_values = [s.value for s in statuses]
                placeholders = ",".join("?" for _ in status_values)
                rows = self._conn.execute(
                    f"""
                    SELECT * FROM sync_operations
                    WHERE status IN ({placeholders})
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (*status_values, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM sync_operations
                    WHERE status != 'discarded'
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            return [self._row_to_op(r) for r in rows]

    def list_pending_operations_fifo(self) -> list[SyncOperation]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM sync_operations
                WHERE status = 'pending'
                ORDER BY created_at ASC
                """
            ).fetchall()
            return [self._row_to_op(r) for r in rows]

    def find_active_ops_for_row(self, row_id: str) -> list[SyncOperation]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM sync_operations
                WHERE status IN ('pending', 'failed')
                  AND (source_row_id = ? OR target_row_id = ?)
                ORDER BY created_at DESC
                """,
                (row_id, row_id),
            ).fetchall()
            return [self._row_to_op(r) for r in rows]

    def update_operation(self, op: SyncOperation) -> None:
        op.updated_at = utc_now()
        with self.transaction() as conn:
            self._insert_or_replace_op(conn, op)

    def clear_accepted_history(self) -> int:
        with self.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM sync_operations WHERE status IN ('accepted', 'discarded')"
            )
            return cursor.rowcount

    def get_sync_summary(self) -> SyncSummary:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT status, COUNT(*) AS cnt
                FROM sync_operations
                WHERE status != 'discarded'
                GROUP BY status
                """
            ).fetchall()
            counts = {row["status"]: int(row["cnt"]) for row in rows}
            return SyncSummary(
                pending=counts.get(OperationStatus.PENDING.value, 0),
                syncing=counts.get(OperationStatus.SYNCING.value, 0),
                accepted=counts.get(OperationStatus.ACCEPTED.value, 0),
                failed=counts.get(OperationStatus.FAILED.value, 0),
            )

    def _insert_or_replace_op(self, conn: sqlite3.Connection, op: SyncOperation) -> None:
        conn.execute(
            """
            INSERT OR REPLACE INTO sync_operations (
                op_id, op_type, status,
                source_playlist_id, source_playlist_title,
                target_playlist_id, target_playlist_title,
                source_row_id, target_row_id,
                video_id, set_video_id, track_title, track_artists,
                add_completed, created_at, updated_at, accepted_at,
                attempts, server_message, error_message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                op.op_id,
                op.op_type.value,
                op.status.value,
                op.source_playlist_id,
                op.source_playlist_title,
                op.target_playlist_id,
                op.target_playlist_title,
                op.source_row_id,
                op.target_row_id,
                op.video_id,
                op.set_video_id,
                op.track_title,
                op.track_artists,
                int(op.add_completed),
                _dt_to_iso(op.created_at),
                _dt_to_iso(op.updated_at),
                _dt_to_iso(op.accepted_at),
                op.attempts,
                op.server_message,
                op.error_message,
            ),
        )

    # ------------------------------------------------------------------
    # Row Mappers
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_playlist(row: sqlite3.Row, pending: int, failed: int) -> Playlist:
        return Playlist(
            playlist_id=row["playlist_id"],
            title=row["title"],
            description=row["description"],
            track_count=int(row["track_count"]),
            privacy=row["privacy"],
            is_editable=bool(row["is_editable"]),
            last_synced_at=_iso_to_dt(row["last_synced_at"]),
            pending_count=pending,
            failed_count=failed,
        )

    @staticmethod
    def _row_to_track(row: sqlite3.Row) -> PlaylistTrack:
        return PlaylistTrack(
            row_id=row["row_id"],
            playlist_id=row["playlist_id"],
            video_id=row["video_id"],
            set_video_id=row["set_video_id"],
            position=int(row["position"]),
            title=row["title"],
            artists=row["artists"],
            album=row["album"],
            duration=row["duration"],
            duration_seconds=int(row["duration_seconds"]),
            thumbnail_url=str(row["thumbnail_url"] or ""),
            is_available=bool(row["is_available"]),
            sync_state=TrackSyncState(row["sync_state"]),
            last_error=row["last_error"],
            updated_at=_iso_to_dt(row["updated_at"]) or utc_now(),
        )

    @staticmethod
    def _row_to_op(row: sqlite3.Row) -> SyncOperation:
        return SyncOperation(
            op_id=row["op_id"],
            op_type=OperationType(row["op_type"]),
            status=OperationStatus(row["status"]),
            source_playlist_id=row["source_playlist_id"],
            source_playlist_title=row["source_playlist_title"],
            target_playlist_id=row["target_playlist_id"],
            target_playlist_title=row["target_playlist_title"],
            source_row_id=row["source_row_id"],
            target_row_id=row["target_row_id"],
            video_id=row["video_id"],
            set_video_id=row["set_video_id"],
            track_title=row["track_title"],
            track_artists=row["track_artists"],
            add_completed=bool(row["add_completed"]),
            created_at=_iso_to_dt(row["created_at"]) or utc_now(),
            updated_at=_iso_to_dt(row["updated_at"]) or utc_now(),
            accepted_at=_iso_to_dt(row["accepted_at"]),
            attempts=int(row["attempts"]),
            server_message=row["server_message"],
            error_message=row["error_message"],
        )
