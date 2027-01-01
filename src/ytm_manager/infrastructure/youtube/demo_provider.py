"""Realistic local sandbox provider for exploring the app before connecting YouTube Music."""

from __future__ import annotations

import copy
import time
from uuid import uuid4

from ytm_manager.domain.exceptions import ProviderError
from ytm_manager.domain.models import (
    CatalogTrack,
    Playlist,
    PlaylistSortMode,
    PlaylistTrack,
    TrackSyncState,
    utc_now,
)


class DemoMusicProvider:
    """In-memory simulated YouTube Music server with realistic latency and dataset."""

    def __init__(self, latency_sec: float = 0.25) -> None:
        self._latency = latency_sec
        self._playlists: dict[str, Playlist] = {}
        self._tracks: dict[str, list[PlaylistTrack]] = {}
        self._seed_demo_data()

    @property
    def provider_name(self) -> str:
        return "Demo Sandbox (симуляція сервера)"

    def _seed_demo_data(self) -> None:
        now = utc_now()
        seed: list[tuple[Playlist, list[tuple[str, str, str, str, str, int]]]] = [
            (
                Playlist(
                    playlist_id="LM",
                    title="Сподобалося",
                    description=(
                        "Автоматичний плейлист уподобаних треків (лише читання / копіювання)"
                    ),
                    privacy="PRIVATE",
                    is_editable=False,
                    last_synced_at=now,
                ),
                [
                    ("vid_001", "Midnight City", "M83", "Hurry Up, We're Dreaming", "4:03", 243),
                    (
                        "vid_002",
                        "Instant Crush",
                        "Daft Punk, Julian Casablancas",
                        "Random Access Memories",
                        "5:37",
                        337,
                    ),
                    ("vid_003", "Time", "Hans Zimmer", "Inception (OST)", "4:35", 275),
                    ("vid_004", "Nightcall", "Kavinsky", "OutRun", "4:18", 258),
                    ("vid_005", "Resonance", "HOME", "Odyssey", "3:32", 212),
                ],
            ),
            (
                Playlist(
                    playlist_id="PL_FOCUS_DEEP",
                    title="Deep Focus & Coding",
                    description="Інструментальна та електронна музика для концентрації",
                    privacy="PRIVATE",
                    is_editable=True,
                    last_synced_at=now,
                ),
                [
                    (
                        "vid_101",
                        "Cornfield Chase",
                        "Hans Zimmer",
                        "Interstellar (OST)",
                        "2:06",
                        126,
                    ),
                    ("vid_102", "A Walk", "Tycho", "Dive", "5:16", 316),
                    ("vid_103", "Awake", "Tycho", "Awake", "4:43", 283),
                    ("vid_104", "Weightless", "Marconi Union", "Weightless", "8:08", 488),
                    # Intentional duplicate for testing deduplication
                    ("vid_102", "A Walk", "Tycho", "Dive", "5:16", 316),
                    ("vid_105", "Kiara", "Bonobo", "Black Sands", "3:50", 230),
                    ("vid_106", "Cirrus", "Bonobo", "The North Borders", "5:52", 352),
                    ("vid_107", "Says", "Nils Frahm", "Spaces", "8:18", 498),
                ],
            ),
            (
                Playlist(
                    playlist_id="PL_DRIVE_NIGHT",
                    title="Нічна дорога",
                    description="Synthwave, retrowave та атмосферний рок",
                    privacy="UNLISTED",
                    is_editable=True,
                    last_synced_at=now,
                ),
                [
                    ("vid_004", "Nightcall", "Kavinsky", "OutRun", "4:18", 258),
                    (
                        "vid_201",
                        "A Real Hero",
                        "College, Electric Youth",
                        "Drive (OST)",
                        "4:27",
                        267,
                    ),
                    ("vid_202", "Sunset", "The Midnight", "Endless Summer", "4:36", 276),
                    ("vid_203", "Days of Thunder", "The Midnight", "Days of Thunder", "5:19", 319),
                    ("vid_204", "Tech Noir", "GUNSHIP", "GUNSHIP", "4:57", 297),
                ],
            ),
            (
                Playlist(
                    playlist_id="PL_UKR_INDIE",
                    title="Український інді та рок",
                    description="Добірка улюблених українських виконавців",
                    privacy="PRIVATE",
                    is_editable=True,
                    last_synced_at=now,
                ),
                [
                    ("vid_301", "Там, де нас нема", "Океан Ельзи", "Там, де нас нема", "3:29", 209),
                    ("vid_302", "Квіти в волоссі", "Бумбокс", "Family Бізнес", "3:36", 216),
                    ("vid_303", "Misto", "ONUKA", "ONUKA", "4:08", 248),
                    ("vid_304", "Спи собі сама", "Скрябін", "Натура", "4:34", 274),
                ],
            ),
        ]

        for pl, raw_tracks in seed:
            built: list[PlaylistTrack] = []
            for idx, (vid, title, artists, album, dur, secs) in enumerate(raw_tracks):
                svid = f"demo_sv_{pl.playlist_id}_{idx}_{vid}"
                built.append(
                    PlaylistTrack(
                        row_id=PlaylistTrack.build_row_id(pl.playlist_id, vid, svid),
                        playlist_id=pl.playlist_id,
                        video_id=vid,
                        set_video_id=svid,
                        position=idx,
                        title=title,
                        artists=artists,
                        album=album,
                        duration=dur,
                        duration_seconds=secs,
                        sync_state=TrackSyncState.SYNCED,
                        updated_at=now,
                    )
                )
            pl.track_count = len(built)
            self._playlists[pl.playlist_id] = pl
            self._tracks[pl.playlist_id] = built

    def get_library_playlists(self) -> list[Playlist]:
        self._sleep()
        return [copy.deepcopy(pl) for pl in self._playlists.values()]

    def get_playlist_tracks(self, playlist_id: str) -> tuple[Playlist, list[PlaylistTrack]]:
        self._sleep()
        pl = self._playlists.get(playlist_id)
        if pl is None:
            raise ProviderError(f"Плейлист {playlist_id} не знайдено на сервері.")
        tracks = [copy.deepcopy(t) for t in self._tracks.get(playlist_id, [])]
        pl_copy = copy.deepcopy(pl)
        pl_copy.track_count = len(tracks)
        return pl_copy, tracks

    def add_tracks(self, playlist_id: str, video_ids: list[str]) -> dict[str, str]:
        self._sleep()
        if playlist_id not in self._playlists:
            raise ProviderError(f"Плейлист {playlist_id} не існує.")
        catalog = self._catalog_by_video_id()
        target_list = self._tracks.setdefault(playlist_id, [])
        result: dict[str, str] = {}
        for vid in video_ids:
            template = catalog.get(vid)
            svid = f"demo_sv_{uuid4().hex[:8]}"
            track = PlaylistTrack(
                row_id=PlaylistTrack.build_row_id(playlist_id, vid, svid),
                playlist_id=playlist_id,
                video_id=vid,
                set_video_id=svid,
                position=len(target_list),
                title=template.title if template else f"Track {vid}",
                artists=template.artists if template else "Unknown Artist",
                album=template.album if template else "",
                duration=template.duration if template else "3:30",
                duration_seconds=template.duration_seconds if template else 210,
                sync_state=TrackSyncState.SYNCED,
            )
            target_list.append(track)
            result[vid] = svid
        self._playlists[playlist_id].track_count = len(target_list)
        return result

    def remove_tracks(self, playlist_id: str, items: list[tuple[str, str]]) -> str:
        self._sleep()
        if playlist_id not in self._playlists:
            raise ProviderError(f"Плейлист {playlist_id} не існує.")
        svids_to_remove = {svid for _, svid in items}
        remaining = [
            t for t in self._tracks.get(playlist_id, []) if t.set_video_id not in svids_to_remove
        ]
        for idx, t in enumerate(remaining):
            t.position = idx
        self._tracks[playlist_id] = remaining
        self._playlists[playlist_id].track_count = len(remaining)
        return "STATUS_SUCCEEDED"

    def unlike_tracks(self, video_ids: list[str]) -> str:
        self._sleep()
        vids = set(video_ids)
        remaining = [t for t in self._tracks.get("LM", []) if t.video_id not in vids]
        for idx, t in enumerate(remaining):
            t.position = idx
        self._tracks["LM"] = remaining
        if "LM" in self._playlists:
            self._playlists["LM"].track_count = len(remaining)
        return "STATUS_SUCCEEDED"

    def create_playlist(
        self,
        title: str,
        description: str = "",
        privacy: str = "PRIVATE",
    ) -> Playlist:
        self._sleep()
        pid = f"PL_DEMO_{uuid4().hex[:8].upper()}"
        pl = Playlist(
            playlist_id=pid,
            title=title,
            description=description,
            track_count=0,
            privacy=privacy,
            is_editable=True,
            last_synced_at=utc_now(),
        )
        self._playlists[pid] = pl
        self._tracks[pid] = []
        return copy.deepcopy(pl)

    def edit_playlist_metadata(
        self,
        playlist_id: str,
        title: str,
        description: str = "",
        privacy: str = "PRIVATE",
    ) -> Playlist:
        self._sleep()
        pl = self._playlists.get(playlist_id)
        if pl is None:
            raise ProviderError(f"Плейлист {playlist_id} не існує.")
        if not pl.is_editable:
            raise ProviderError("Плейлист доступний лише для читання.")
        pl.title = title
        pl.description = description
        pl.privacy = privacy
        pl.last_synced_at = utc_now()
        return copy.deepcopy(pl)

    def delete_playlist(self, playlist_id: str) -> str:
        self._sleep()
        pl = self._playlists.get(playlist_id)
        if pl is None:
            raise ProviderError(f"Плейлист {playlist_id} не існує.")
        if not pl.is_editable:
            raise ProviderError("Системний плейлист не можна видалити.")
        self._playlists.pop(playlist_id, None)
        self._tracks.pop(playlist_id, None)
        return "STATUS_SUCCEEDED"

    def set_playlist_sort_order(
        self,
        playlist_id: str,
        sort_mode: PlaylistSortMode,
    ) -> str:
        self._sleep()
        pl = self._playlists.get(playlist_id)
        if pl is None:
            raise ProviderError(f"Плейлист {playlist_id} не існує.")
        if not pl.is_editable:
            raise ProviderError("Плейлист доступний лише для читання.")

        tracks = self._tracks.get(playlist_id, [])
        if sort_mode == PlaylistSortMode.NEWEST_FIRST:
            tracks.sort(key=lambda t: t.set_video_id or t.row_id, reverse=True)
        elif sort_mode == PlaylistSortMode.NEWEST_LAST:
            tracks.sort(key=lambda t: t.set_video_id or t.row_id)
        elif sort_mode == PlaylistSortMode.TITLE:
            tracks.sort(key=lambda t: t.title.lower())
        elif sort_mode == PlaylistSortMode.ARTIST:
            tracks.sort(key=lambda t: t.artists.lower())
        elif sort_mode == PlaylistSortMode.ALBUM:
            tracks.sort(key=lambda t: t.album.lower())

        for idx, track in enumerate(tracks):
            track.position = idx
        return "STATUS_SUCCEEDED"

    def search_catalog(
        self,
        query: str,
        filter_type: str | None = "songs",
        limit: int = 30,
    ) -> list[CatalogTrack]:
        self._sleep()
        q = query.strip().lower()
        if not q:
            return []

        extra_catalog = [
            CatalogTrack(
                "vid_cat_01", "Starlight", "Muse", "Black Holes and Revelations", "4:00", 240
            ),
            CatalogTrack("vid_cat_02", "Time is Running Out", "Muse", "Absolution", "3:56", 236),
            CatalogTrack("vid_cat_03", "Veridis Quo", "Daft Punk", "Discovery", "5:45", 345),
            CatalogTrack("vid_cat_04", "Intro", "The xx", "xx", "2:07", 127),
            CatalogTrack("vid_cat_05", "Обійми", "Океан Ельзи", "Земля", "3:44", 224),
            CatalogTrack("vid_cat_06", "Шум", "Go_A", "SHUM", "2:52", 172),
        ]
        pool: dict[str, CatalogTrack] = {t.video_id: t for t in extra_catalog}
        for t in self._catalog_by_video_id().values():
            pool.setdefault(
                t.video_id,
                CatalogTrack(
                    video_id=t.video_id,
                    title=t.title,
                    artists=t.artists,
                    album=t.album,
                    duration=t.duration,
                    duration_seconds=t.duration_seconds,
                    thumbnail_url=t.thumbnail_url,
                ),
            )

        hits = [
            ct
            for ct in pool.values()
            if q in ct.title.lower() or q in ct.artists.lower() or q in ct.album.lower()
        ]
        return hits[:limit]

    def _catalog_by_video_id(self) -> dict[str, PlaylistTrack]:
        catalog: dict[str, PlaylistTrack] = {}
        for tracks in self._tracks.values():
            for t in tracks:
                catalog.setdefault(t.video_id, t)
        return catalog

    def _sleep(self) -> None:
        if self._latency > 0:
            time.sleep(self._latency)
