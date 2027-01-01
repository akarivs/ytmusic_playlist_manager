"""Transparent, customizable detector for Russian-language and Russian-origin tracks."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from ytm_manager.domain.models import PlaylistTrack

# Cyrillic characters exclusive to Russian (never present in Ukrainian alphabet)
_RU_ONLY_CHARS = re.compile(r"[ыэъё]", re.IGNORECASE)
# Cyrillic characters exclusive to Ukrainian (protective signal against false positives)
_UK_ONLY_CHARS = re.compile(r"[єіїґ]", re.IGNORECASE)
_ANY_CYRILLIC = re.compile(r"[а-яА-ЯёЁєЄїЇіІґҐ]")
_WORD_RE = re.compile(r"[а-яёєіїґ]+", re.IGNORECASE)
_ARTIST_SPLIT_RE = re.compile(r"\s*(?:,|&|\bfeat\.?\b|\bft\.?\b|×|\bvs\.?\b)\s*", re.IGNORECASE)

# Unambiguously Russian words (distinct from Ukrainian equivalents in spelling)
_STRONG_RU_WORDS: frozenset[str] = frozenset(
    {
        "и",
        "что",
        "это",
        "как",
        "ты",
        "мне",
        "тебя",
        "меня",
        "тебе",
        "мной",
        "тобой",
        "ночь",
        "ночью",
        "любовь",
        "люблю",
        "дождь",
        "город",
        "снег",
        "жизнь",
        "жизни",
        "сердце",
        "ветер",
        "солнце",
        "время",
        "песня",
        "сказка",
        "здесь",
        "всегда",
        "никогда",
        "просто",
        "очень",
        "снова",
        "опять",
        "рядом",
        "вместе",
        "почему",
        "сегодня",
        "вчера",
        "завтра",
        "привет",
        "прости",
        "нельзя",
        "нужно",
        "хватит",
        "слезы",
        "огонь",
        "весна",
        "осень",
        "свет",
        "тень",
        "боль",
        "уходи",
        "вернись",
        "пошли",
        "хочу",
        "знаю",
        "помню",
        "только",
        "больше",
        "меньше",
        "если",
        "когда",
        "теперь",
        "потом",
        "пока",
        "спасибо",
        "девочка",
        "мальчик",
        "парень",
        "девушка",
        "друзья",
        "счастье",
        "мечта",
        "звезда",
        "звезды",
        "облака",
        "крылья",
        "голос",
        "глаза",
        "губы",
        "руки",
        "поезд",
        "улица",
        "окно",
        "дверь",
        "ключ",
        "мост",
        "путь",
        "шаг",
        "мир",
        "дом",
    }
)

# Curated normalized artist names (exact artist-token match to avoid English substring misfires)
BUILTIN_RU_ARTISTS: frozenset[str] = frozenset(
    {
        "morgenshtern",
        "моргенштерн",
        "oxxxymiron",
        "оксимирон",
        "miyagi",
        "miyagi & andy panda",
        "miyagi & эндшпиль",
        "andy panda",
        "эндшпиль",
        "баста",
        "basta",
        "ноганно",
        "земфира",
        "zemfira",
        "кино",
        "виктор цой",
        "король и шут",
        "княzz",
        "кукрыниксы",
        "би-2",
        "би 2",
        "сплин",
        "ддт",
        "ария",
        "кипелов",
        "сектор газа",
        "ленинград",
        "руки вверх",
        "мумий тролль",
        "агата кристи",
        "наутилус помпилиус",
        "звери",
        "градусы",
        "лсп",
        "pharaoh",
        "kizaru",
        "big baby tape",
        "gone.fludd",
        "mayot",
        "macan",
        "instasamka",
        "инстасамка",
        "три дня дождя",
        "молчат дома",
        "molchat doma",
        "пошлая молли",
        "zivert",
        "jony",
        "hammali & navai",
        "hammali",
        "navai",
        "егор крид",
        "тимати",
        "мот",
        "полина гагарина",
        "любэ",
        "любе",
        "shaman",
        "шаман",
        "олег газманов",
        "григорий лепс",
        "лепс",
        "валерий меладзе",
        "меладзе",
        "t.a.t.u.",
        "тату",
        "ic3peak",
        "little big",
        "slava marlow",
        "слава марлоу",
        "markul",
        "feduk",
        "элджей",
        "allj",
        "obladaet",
        "boulevard depo",
        "saluki",
        "pyrokinesis",
        "gspd",
        "dead blonde",
        "порнофильмы",
        "noize mc",
        "монеточка",
        "каста",
        "ак-47",
        "гуф",
        "guf",
        "пикник",
        "гражданская оборона",
        "егор летов",
        "serebro",
        "серебро",
        "нюша",
        "дима билан",
        "сергей лазарев",
        "филипп киркоров",
        "николай басков",
        "дискотека авария",
        "чайф",
        "смысловые галлюцинации",
        "танцы минус",
        "uma2rman",
        "умат2рман",
        "ночные снайперы",
        "мельница",
        "louna",
        "слот",
        "stigmata",
        "amatory",
        "animal джаz",
        "lumen",
        "тараканы!",
        "кишлак",
        "автостопом по фазе сна",
        "полматери",
        "буерак",
        "перемотка",
        "motorama",
        "сироткин",
        "sirotkin",
        "дора",
        "мэйби бэйби",
        "френдзона",
        "алена швец",
        "алёна швец",
        "тринадцать карат",
        "xolidayboy",
        "клава кока",
        "anna asti",
        "artik & asti",
        "dabro",
        "gayazov$ brother$",
        "niletto",
        "хабиб",
        "ваня дмитриенко",
        "миа бойка",
        "mia boyka",
        "og buda",
        "soda luv",
        "scally milano",
        "uglystephan",
        "bushido zho",
        "aarne",
        "toxi$",
        "friendly thug 52 ngg",
        "alblak 52",
        "ramil'",
        "rauf & faik",
        "хаски",
        "shortparis",
        "дайте танк (!)",
        "дайте танк",
        "сбпч",
        "дельфин",
        "каспийский груз",
        "гио пика",
        "gio pika",
        "смоки мо",
        "25/17",
        "loc-dog",
        "машина времени",
        "аквариум",
        "крематорий",
        "алиса",
        "чичерина",
        "ласковый май",
        "стас михайлов",
        "михаил круг",
        "бутырка",
        "михаил шуфутинский",
        "владимир высоцкий",
    }
)


class RuMatchConfidence(StrEnum):
    """Confidence level of a Russian music detection match."""

    HIGH = "high"
    MEDIUM = "medium"


@dataclass(frozen=True)
class RuMatch:
    """Represents a flagged track with a human-readable explanation."""

    track: PlaylistTrack
    confidence: RuMatchConfidence
    reason: str
    matched_artist: str | None = None


@dataclass
class RuFilterRules:
    """User-customizable artist and track allowlist/blocklist persisted to JSON."""

    blocked_artists: set[str] = field(default_factory=set)
    allowed_artists: set[str] = field(default_factory=set)
    allowed_video_ids: set[str] = field(default_factory=set)
    allowed_video_labels: dict[str, str] = field(default_factory=dict)

    _GENERIC_ARTISTS = frozenset({"невідомий виконавець", "unknown artist", "various artists"})

    @staticmethod
    def normalize(name: str) -> str:
        return " ".join(name.strip().lower().split())

    def add_blocked(self, artist: str) -> None:
        norm = self.normalize(artist)
        if norm:
            self.blocked_artists.add(norm)
            self.allowed_artists.discard(norm)

    def remove_blocked(self, artist: str) -> None:
        self.blocked_artists.discard(self.normalize(artist))

    def add_allowed(self, artist: str) -> None:
        norm = self.normalize(artist)
        if norm and norm not in self._GENERIC_ARTISTS:
            self.allowed_artists.add(norm)
            self.blocked_artists.discard(norm)

    def remove_allowed(self, artist: str) -> None:
        self.allowed_artists.discard(self.normalize(artist))

    def add_allowed_video(self, video_id: str, label: str = "") -> None:
        vid = video_id.strip()
        if vid:
            self.allowed_video_ids.add(vid)
            if label.strip():
                self.allowed_video_labels[vid] = label.strip()

    def remove_allowed_video(self, video_id: str) -> None:
        vid = video_id.strip()
        self.allowed_video_ids.discard(vid)
        self.allowed_video_labels.pop(vid, None)

    def add_allowed_track(self, track: PlaylistTrack, include_artists: bool = True) -> None:
        """Whitelist a specific track (and optionally all of its non-generic artists)."""
        label = f"{track.title} — {track.artists}" if track.artists else track.title
        self.add_allowed_video(track.video_id, label=label)
        if include_artists:
            full_norm = self.normalize(track.artists)
            if full_norm and full_norm not in self._GENERIC_ARTISTS:
                self.add_allowed(full_norm)
            for token in split_artists(track.artists):
                if token not in self._GENERIC_ARTISTS:
                    self.add_allowed(token)


def load_ru_rules(path: Path) -> RuFilterRules:
    """Load persisted custom RU filter rules from disk."""
    if not path.exists():
        return RuFilterRules()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw_labels = raw.get("allowed_video_labels", {})
        labels = (
            {str(k).strip(): str(v).strip() for k, v in raw_labels.items() if k and v}
            if isinstance(raw_labels, dict)
            else {}
        )
        return RuFilterRules(
            blocked_artists={
                RuFilterRules.normalize(x) for x in raw.get("blocked_artists", []) if x
            },
            allowed_artists={
                RuFilterRules.normalize(x) for x in raw.get("allowed_artists", []) if x
            },
            allowed_video_ids={
                str(x).strip() for x in raw.get("allowed_video_ids", []) if str(x).strip()
            },
            allowed_video_labels=labels,
        )
    except (OSError, ValueError, TypeError):
        return RuFilterRules()


def save_ru_rules(rules: RuFilterRules, path: Path) -> None:
    """Atomically save custom RU filter rules to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "blocked_artists": sorted(rules.blocked_artists),
        "allowed_artists": sorted(rules.allowed_artists),
        "allowed_video_ids": sorted(rules.allowed_video_ids),
        "allowed_video_labels": {
            vid: rules.allowed_video_labels[vid]
            for vid in sorted(rules.allowed_video_ids)
            if vid in rules.allowed_video_labels
        },
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def split_artists(artists_field: str) -> list[str]:
    """Split a combined artist display string into individual normalized tokens."""
    if not artists_field:
        return []
    parts = [RuFilterRules.normalize(p) for p in _ARTIST_SPLIT_RE.split(artists_field)]
    return [p for p in parts if p]


def analyze_track(track: PlaylistTrack, rules: RuFilterRules | None = None) -> RuMatch | None:
    """Analyze a single track and return a RuMatch if Russian origin/language is detected."""
    active_rules = rules or RuFilterRules()
    artist_tokens = split_artists(track.artists)
    full_artist_norm = RuFilterRules.normalize(track.artists)

    # 1. Explicit user allowlist check (unless another collaborating artist is explicitly blocked)
    explicit_block = active_rules.blocked_artists
    for token in [full_artist_norm, *artist_tokens]:
        if token and token in explicit_block:
            return RuMatch(
                track=track,
                confidence=RuMatchConfidence.HIGH,
                reason=f"Виконавець у вашому чорному списку ({token})",
                matched_artist=token,
            )

    if track.video_id and track.video_id in active_rules.allowed_video_ids:
        return None

    if artist_tokens and all(tok in active_rules.allowed_artists for tok in artist_tokens):
        return None
    if full_artist_norm and full_artist_norm in active_rules.allowed_artists:
        return None

    # 2. Built-in curated RU artists (exact artist token match)
    for token in [full_artist_norm, *artist_tokens]:
        if token and token in BUILTIN_RU_ARTISTS:
            return RuMatch(
                track=track,
                confidence=RuMatchConfidence.HIGH,
                reason=f"Виконавець у базі RU ({token})",
                matched_artist=token,
            )

    combined_text = f"{track.title} {track.artists} {track.album}"

    # 3. Exclusive Russian Cyrillic letters (ы, э, ъ, ё)
    ru_chars = sorted({ch.lower() for ch in _RU_ONLY_CHARS.findall(combined_text)})
    if ru_chars:
        joined = "/".join(ru_chars)
        return RuMatch(
            track=track,
            confidence=RuMatchConfidence.HIGH,
            reason=f"Російські літери ({joined})",
            matched_artist=artist_tokens[0] if artist_tokens else None,
        )

    # 4. Ukrainian protective letters (є, ї, і, ґ) -> do not trigger generic Cyrillic heuristic
    if _UK_ONLY_CHARS.search(combined_text):
        return None

    # 5. Cyrillic without Ukrainian letters + unambiguously Russian words -> Medium confidence
    if _ANY_CYRILLIC.search(combined_text):
        words = {w.lower() for w in _WORD_RE.findall(combined_text)}
        hits = sorted(words & _STRONG_RU_WORDS)
        if hits:
            sample = ", ".join(hits[:3])
            return RuMatch(
                track=track,
                confidence=RuMatchConfidence.MEDIUM,
                reason=f"Ймовірно рос. текст ({sample})",
                matched_artist=artist_tokens[0] if artist_tokens else None,
            )

    return None


def scan_tracks_for_ru(
    tracks: list[PlaylistTrack],
    rules: RuFilterRules | None = None,
) -> list[RuMatch]:
    """Scan a list of tracks and return matches sorted with HIGH confidence first."""
    matches: list[RuMatch] = []
    for track in tracks:
        match = analyze_track(track, rules)
        if match is not None:
            matches.append(match)
    matches.sort(
        key=lambda m: (0 if m.confidence == RuMatchConfidence.HIGH else 1, m.track.position)
    )
    return matches
