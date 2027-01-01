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
    CatalogTrack,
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
        # Maps LM display videoId -> real likeButtonRenderer.target.videoId.
        # YouTube Music sometimes remaps an old liked videoId to a newer canonical ATV;
        # rate_song(INDIFFERENT) MUST target the original liked videoId or LM keeps the track.
        self._lm_like_targets: dict[str, str] = {}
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
                raw = self._fetch_liked_songs_with_like_targets()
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
            thumbs = item.get("thumbnails") or []
            thumb_url = ""
            if isinstance(thumbs, list):
                for entry in thumbs:
                    if isinstance(entry, dict) and entry.get("url"):
                        thumb_url = str(entry["url"]).strip()
                        break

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
                    thumbnail_url=thumb_url,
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

        # Lazily populate display_video_id -> real like target map if needed (e.g. after restart)
        if any(vid not in self._lm_like_targets for vid in video_ids):
            try:
                self._fetch_liked_songs_with_like_targets()
            except Exception:
                logger.warning("Could not refresh LM like-target map before unlike", exc_info=True)

        for vid in video_ids:
            target_vid = self._lm_like_targets.get(vid, vid)
            if target_vid != vid:
                logger.info("Unliking LM track %s via remapped like target %s", vid, target_vid)

            if self._last_unlike_monotonic > 0 and self.UNLIKE_REQUEST_DELAY_SECONDS > 0:
                elapsed = time.monotonic() - self._last_unlike_monotonic
                remaining = self.UNLIKE_REQUEST_DELAY_SECONDS - elapsed
                if remaining > 0:
                    time.sleep(remaining)
            try:
                response = self._client.rate_song(target_vid, LikeStatus.INDIFFERENT)
            except Exception as exc:
                _raise_provider_error(exc, f"Помилка зняття лайку з треку {vid}")
            self._last_unlike_monotonic = time.monotonic()
            self._update_consistency_token_jar(response)
            if isinstance(response, dict) and "error" in response:
                raise ProviderError(
                    f"Сервер відхилив зняття лайку для {vid}: {response['error']}"
                )
        return "STATUS_SUCCEEDED"

    def _fetch_liked_songs_with_like_targets(self) -> dict[str, Any]:
        """Fetch LM via ytmusicapi while capturing real likeButtonRenderer target videoIds."""
        captured: dict[str, str] = {}
        orig_send = getattr(self._client, "_send_request", None)
        if not callable(orig_send):
            return self._client.get_liked_songs(limit=5000)

        def _intercepting_send(*args: Any, **kwargs: Any) -> Any:
            resp = orig_send(*args, **kwargs)
            self._extract_lm_like_targets(resp, captured)
            return resp

        self._client._send_request = _intercepting_send  # type: ignore[method-assign]
        try:
            raw = self._client.get_liked_songs(limit=5000)
        finally:
            self._client._send_request = orig_send  # type: ignore[method-assign]

        if captured:
            self._lm_like_targets = captured
            remapped = sum(1 for k, v in captured.items() if k != v)
            logger.debug(
                "Captured %d LM like targets (%d remapped videoIds)",
                len(captured),
                remapped,
            )
        return raw

    @classmethod
    def _extract_lm_like_targets(cls, node: Any, out: dict[str, str]) -> None:
        """Walk raw VLLM browse JSON and map display videoId -> likeEndpoint target videoId."""
        if isinstance(node, list):
            for item in node:
                cls._extract_lm_like_targets(item, out)
            return
        if not isinstance(node, dict):
            return

        renderer = node.get("musicResponsiveListItemRenderer")
        if isinstance(renderer, dict):
            display_vid = cls._renderer_display_video_id(renderer)
            like_vid = cls._renderer_like_target_video_id(renderer)
            if display_vid and like_vid:
                out[display_vid] = like_vid
            return

        for value in node.values():
            if isinstance(value, (dict, list)):
                cls._extract_lm_like_targets(value, out)

    @staticmethod
    def _renderer_display_video_id(renderer: dict[str, Any]) -> str | None:
        pid = (renderer.get("playlistItemData") or {}).get("videoId")
        if pid:
            return str(pid).strip()
        overlay = renderer.get("overlay") or {}
        play_btn = overlay.get("musicItemThumbnailOverlayRenderer", {}).get("content", {}).get(
            "musicPlayButtonRenderer", {}
        )
        nav = play_btn.get("playNavigationEndpoint", {})
        watch = nav.get("watchEndpoint") or {}
        vid = watch.get("videoId")
        return str(vid).strip() if vid else None

    @staticmethod
    def _renderer_like_target_video_id(renderer: dict[str, Any]) -> str | None:
        menu = (renderer.get("menu") or {}).get("menuRenderer") or {}
        for btn in menu.get("topLevelButtons") or []:
            like_btn = btn.get("likeButtonRenderer") if isinstance(btn, dict) else None
            if isinstance(like_btn, dict):
                vid = (like_btn.get("target") or {}).get("videoId")
                if vid:
                    return str(vid).strip()
                for ep in like_btn.get("serviceEndpoints") or []:
                    like_ep = ep.get("likeEndpoint") if isinstance(ep, dict) else None
                    if isinstance(like_ep, dict) and like_ep.get("status") == "INDIFFERENT":
                        tvid = (like_ep.get("target") or {}).get("videoId")
                        if tvid:
                            return str(tvid).strip()
        for item in menu.get("items") or []:
            svc = item.get("menuServiceItemRenderer") if isinstance(item, dict) else None
            if isinstance(svc, dict):
                like_ep = (svc.get("serviceEndpoint") or {}).get("likeEndpoint")
                if isinstance(like_ep, dict) and like_ep.get("status") == "INDIFFERENT":
                    tvid = (like_ep.get("target") or {}).get("videoId")
                    if tvid:
                        return str(tvid).strip()
        return None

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

    def search_catalog(
        self,
        query: str,
        filter_type: str | None = "songs",
        limit: int = 30,
    ) -> list[CatalogTrack]:
        clean = query.strip()
        if not clean:
            return []
        try:
            raw_results = self._client.search(clean, filter=filter_type, limit=limit)
        except Exception as exc:
            _raise_provider_error(exc, "Помилка пошуку в каталозі YouTube Music")

        tracks: list[CatalogTrack] = []
        seen_vids: set[str] = set()
        for item in raw_results or []:
            if not isinstance(item, dict):
                continue
            vid = str(item.get("videoId") or "").strip()
            if not vid or vid in seen_vids:
                continue
            seen_vids.add(vid)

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
            thumbs = item.get("thumbnails") or []
            thumb_url = ""
            if isinstance(thumbs, list):
                for entry in thumbs:
                    if isinstance(entry, dict) and entry.get("url"):
                        thumb_url = str(entry["url"]).strip()
                        break

            tracks.append(
                CatalogTrack(
                    video_id=vid,
                    title=str(item.get("title") or "Unknown Track").strip(),
                    artists=artists or "Unknown Artist",
                    album=album,
                    duration=duration,
                    duration_seconds=duration_seconds,
                    thumbnail_url=thumb_url,
                    result_type=str(item.get("resultType") or "song"),
                )
            )
        return tracks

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
                if not isinstance(entry, dict):
                    continue
                # ytmusicapi.add_playlist_items unwraps playlistEditVideoAddedResultData into
                # flat {"videoId": ..., "setVideoId": ...} dicts, while raw responses nest it.
                added = entry.get("playlistEditVideoAddedResultData")
                data = added if isinstance(added, dict) else entry
                vid = data.get("videoId")
                svid = data.get("setVideoId")
                if vid and svid:
                    svid_map[str(vid)] = str(svid)
            return svid_map

        raise ProviderError(f"Невідома відповідь сервера для {action}: {response!r}")
