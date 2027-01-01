"""Live YouTube Music API adapter built on top of ytmusicapi."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

from ytmusicapi import YTMusic
from ytmusicapi.models.content.enums import LikeStatus, PlaylistSortOrder

from ytm_manager.domain.exceptions import AuthError, ProviderError, SessionExpiredError
from ytm_manager.domain.models import (
    Playlist,
    PlaylistSortMode,
    PlaylistTrack,
    TrackSyncState,
    utc_now,
)
from ytm_manager.infrastructure.youtube.auth import validate_auth_file

logger = logging.getLogger(__name__)

# Special YouTube Music system playlists that cannot be edited via edit_playlist / delete
READONLY_PLAYLIST_IDS = {"LM", "SE", "SS"}

_SESSION_EXPIRED_MARKERS = (
    "http 401",
    "http 403",
    "401:",
    "403:",
    "unauthorized",
    "login_required",
    "please sign in",
    "sign in to confirm",
    "invalid cookie",
    "unauthenticated",
    "sapisid",
)


def _raise_provider_error(exc: Exception, context: str) -> None:
    """Classify ytmusicapi exceptions into SessionExpiredError vs generic ProviderError."""
    raw = str(exc)
    lower = raw.lower()
    if any(marker in lower for marker in _SESSION_EXPIRED_MARKERS):
        raise SessionExpiredError(
            f"Сесія YouTube Music застаріла або відхилена сервером ({context}).\nДеталі: {raw}"
        ) from exc
    raise ProviderError(f"{context}: {raw}") from exc


def _parse_duration_seconds(duration: str, fallback: Any = None) -> int:
    if isinstance(fallback, int) and fallback >= 0:
        return fallback
    if not duration:
        return 0
    parts = duration.split(":")
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return 0
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    if len(nums) == 3:
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return 0


def _parse_int(value: Any, default: int = 0) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        digits = "".join(ch for ch in value if ch.isdigit())
        return int(digits) if digits else default
    return default


class YTMusicProvider:
    """Adapter implementing MusicProvider using ytmusicapi."""

    # YouTube Music silently drops rapid back-to-back like/removelike RPCs while still
    # returning HTTP 200. Pacing requests + forwarding consistencyTokenJar avoids drops.
    UNLIKE_REQUEST_DELAY_SECONDS: float = 1.5
    UNLIKE_VERIFY_SETTLE_SECONDS: float = 2.0

    def __init__(self, auth_path: Path) -> None:
        validate_auth_file(auth_path)
        self._auth_path = auth_path
        self._last_unlike_monotonic: float = 0.0
        try:
            self._client = YTMusic(str(auth_path))
        except Exception as exc:
            raise AuthError(f"Не вдалося ініціалізувати клієнт YouTube Music: {exc}") from exc

    @property
    def provider_name(self) -> str:
        return "YouTube Music"

    def get_library_playlists(self) -> list[Playlist]:
        try:
            raw_list = self._client.get_library_playlists(limit=None)
        except Exception as exc:
            _raise_provider_error(exc, "Помилка завантаження списку плейлистів із YouTube Music")

        playlists: list[Playlist] = []
        for item in raw_list:
            pid = str(item.get("playlistId") or "").strip()
            if not pid:
                continue
            title = str(item.get("title") or "Без назви").strip()
            description = str(item.get("description") or "").strip()
            count = _parse_int(item.get("count"), default=0)
            playlists.append(
                Playlist(
                    playlist_id=pid,
                    title=title,
                    description=description,
                    track_count=count,
                    privacy="PRIVATE",
                    is_editable=pid not in READONLY_PLAYLIST_IDS,
                )
            )
        return playlists

    def get_playlist_tracks(self, playlist_id: str) -> tuple[Playlist, list[PlaylistTrack]]:
        try:
            if playlist_id == "LM":
                raw = self._client.get_liked_songs(limit=5000)
            else:
                raw = self._client.get_playlist(playlist_id, limit=None)
        except Exception as exc:
            _raise_provider_error(exc, f"Помилка завантаження треків плейлиста {playlist_id}")

        raw_tracks = raw.get("tracks") or []
        now = utc_now()
        tracks: list[PlaylistTrack] = []

        for idx, item in enumerate(raw_tracks):
            video_id = str(item.get("videoId") or "").strip()
            if not video_id:
                continue
            set_video_id = item.get("setVideoId")
            set_video_id_str = str(set_video_id).strip() if set_video_id else None

            artists_list = item.get("artists") or []
            artists = ", ".join(
                str(a.get("name", "")).strip()
                for a in artists_list
                if isinstance(a, dict) and a.get("name")
            )
            album_obj = item.get("album")
            album = str(album_obj.get("name", "")).strip() if isinstance(album_obj, dict) else ""
            duration = str(item.get("duration") or "").strip()
            duration_seconds = _parse_duration_seconds(duration, item.get("duration_seconds"))

            row_id = PlaylistTrack.build_row_id(
                playlist_id=playlist_id,
                video_id=video_id,
                set_video_id=set_video_id_str,
                fallback_index=idx,
            )
            tracks.append(
                PlaylistTrack(
                    row_id=row_id,
                    playlist_id=playlist_id,
                    video_id=video_id,
                    set_video_id=set_video_id_str,
                    position=idx,
                    title=str(item.get("title") or "Невідомий трек").strip(),
                    artists=artists or "Невідомий виконавець",
                    album=album,
                    duration=duration,
                    duration_seconds=duration_seconds,
                    is_available=bool(item.get("isAvailable", True)),
                    sync_state=TrackSyncState.SYNCED,
                    updated_at=now,
                )
            )

        is_editable = playlist_id not in READONLY_PLAYLIST_IDS and (
            bool(raw.get("owned", True)) or any(t.set_video_id for t in tracks)
        )
        playlist = Playlist(
            playlist_id=playlist_id,
            title=str(raw.get("title") or "Плейлист").strip(),
            description=str(raw.get("description") or "").strip(),
            track_count=len(tracks),
            privacy=str(raw.get("privacy") or "PRIVATE"),
            is_editable=is_editable,
            last_synced_at=now,
        )
        return playlist, tracks

    def add_tracks(self, playlist_id: str, video_ids: list[str]) -> dict[str, str]:
        if not video_ids:
            return {}
        try:
            response = self._client.add_playlist_items(
                playlistId=playlist_id,
                videoIds=video_ids,
                duplicates=True,
            )
        except Exception as exc:
            _raise_provider_error(exc, "Помилка додавання треків на сервері")

        return self._validate_edit_response(response, action="add_playlist_items")

    def remove_tracks(self, playlist_id: str, items: list[tuple[str, str]]) -> str:
        if not items:
            return "STATUS_SUCCEEDED"
        payload = [{"videoId": vid, "setVideoId": svid} for vid, svid in items]
        try:
            response = self._client.remove_playlist_items(
                playlistId=playlist_id,
                videos=payload,
            )
        except Exception as exc:
            _raise_provider_error(exc, "Помилка видалення треків на сервері")

        self._validate_edit_response(response, action="remove_playlist_items")
        return "STATUS_SUCCEEDED"

    def unlike_tracks(self, video_ids: list[str]) -> str:
        if not video_ids:
            return "STATUS_SUCCEEDED"
        for vid in video_ids:
            if self._last_unlike_monotonic > 0 and self.UNLIKE_REQUEST_DELAY_SECONDS > 0:
                elapsed = time.monotonic() - self._last_unlike_monotonic
                remaining = self.UNLIKE_REQUEST_DELAY_SECONDS - elapsed
                if remaining > 0:
                    time.sleep(remaining)
            try:
                response = self._client.rate_song(vid, LikeStatus.INDIFFERENT)
            except Exception as exc:
                _raise_provider_error(exc, f"Помилка зняття лайку з треку {vid}")
            self._last_unlike_monotonic = time.monotonic()
            self._update_consistency_token_jar(response)
            if isinstance(response, dict) and "error" in response:
                raise ProviderError(
                    f"Сервер відхилив зняття лайку для {vid}: {response['error']}"
                )
        return "STATUS_SUCCEEDED"

    def _update_consistency_token_jar(self, response: Any) -> None:
        """Forward Google's consistencyTokenJar into subsequent requests for read-your-writes."""
        if not isinstance(response, dict):
            return
        jar = (response.get("responseContext") or {}).get("consistencyTokenJar")
        if not isinstance(jar, dict):
            return
        encrypted = jar.get("encryptedTokenJarContents")
        if not encrypted:
            return
        context = getattr(self._client, "context", None)
        if isinstance(context, dict):
            request_ctx = context.setdefault("request", {})
            if isinstance(request_ctx, dict):
                request_ctx["consistencyTokenJars"] = [
                    {"encryptedTokenJarContents": str(encrypted)}
                ]

    def create_playlist(
        self,
        title: str,
        description: str = "",
        privacy: str = "PRIVATE",
    ) -> Playlist:
        try:
            result = self._client.create_playlist(
                title=title,
                description=description,
                privacy_status=privacy,
            )
        except Exception as exc:
            _raise_provider_error(exc, "Помилка створення плейлиста")

        if not isinstance(result, str) or not result.strip():
            raise ProviderError(f"Сервер повернув неочікувану відповідь при створенні: {result}")

        return Playlist(
            playlist_id=result.strip(),
            title=title,
            description=description,
            track_count=0,
            privacy=privacy,
            is_editable=True,
            last_synced_at=utc_now(),
        )

    def edit_playlist_metadata(
        self,
        playlist_id: str,
        title: str,
        description: str = "",
        privacy: str = "PRIVATE",
    ) -> Playlist:
        if playlist_id in READONLY_PLAYLIST_IDS:
            raise ProviderError("Системний плейлист не можна редагувати.")
        try:
            response = self._client.edit_playlist(
                playlistId=playlist_id,
                title=title,
                description=description,
                privacyStatus=privacy,
            )
        except Exception as exc:
            _raise_provider_error(exc, "Помилка редагування плейлиста")

        self._validate_edit_response(response, action="edit_playlist(metadata)")
        return Playlist(
            playlist_id=playlist_id,
            title=title,
            description=description,
            privacy=privacy,
            is_editable=True,
            last_synced_at=utc_now(),
        )

    def delete_playlist(self, playlist_id: str) -> str:
        if playlist_id in READONLY_PLAYLIST_IDS:
            raise ProviderError("Системний плейлист не можна видалити.")
        try:
            response = self._client.delete_playlist(playlist_id)
        except Exception as exc:
            _raise_provider_error(exc, "Помилка видалення плейлиста")

        if isinstance(response, str) and not response.strip():
            return "STATUS_SUCCEEDED"
        if response is None:
            return "STATUS_SUCCEEDED"
        if isinstance(response, dict) and "error" in response:
            raise ProviderError(f"Сервер відхилив видалення плейлиста: {response['error']}")
        return "STATUS_SUCCEEDED"

    def set_playlist_sort_order(
        self,
        playlist_id: str,
        sort_mode: PlaylistSortMode,
    ) -> str:
        if playlist_id in READONLY_PLAYLIST_IDS:
            raise ProviderError(
                "Для системного плейлиста «Сподобалося» серверне сортування недоступне — "
                "використовуйте локальне сортування таблиці."
            )
        try:
            ytm_order = PlaylistSortOrder(sort_mode.value)
            response = self._client.edit_playlist(
                playlistId=playlist_id,
                sortOrder=ytm_order,
            )
        except Exception as exc:
            _raise_provider_error(exc, "Помилка зміни сортування плейлиста на сервері")

        self._validate_edit_response(response, action="edit_playlist(sortOrder)")
        return "STATUS_SUCCEEDED"

    @staticmethod
    def _validate_edit_response(response: Any, action: str) -> dict[str, str]:
        """Verify YouTube Music server acceptance and extract returned setVideoIds."""
        if isinstance(response, str):
            if "SUCCEEDED" in response.upper():
                return {}
            raise ProviderError(f"Сервер відхилив {action}: {response}")

        if isinstance(response, dict):
            status = str(response.get("status") or "")
            if status and "SUCCEEDED" not in status.upper():
                raise ProviderError(f"Сервер повернув статус {status} для {action}.")

            svid_map: dict[str, str] = {}
            for entry in response.get("playlistEditResults") or []:
                added = entry.get("playlistEditVideoAddedResultData")
                if isinstance(added, dict):
                    vid = added.get("videoId")
                    svid = added.get("setVideoId")
                    if vid and svid:
                        svid_map[str(vid)] = str(svid)
            return svid_map

        raise ProviderError(f"Невідома відповідь сервера для {action}: {response!r}")
