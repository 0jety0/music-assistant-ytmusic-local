"""Discoveries: songs close to what was played recently, not in the library yet.

Seeds are the latest fully played tracks, one per artist. Each seed's official
YouTube Music radio is fetched (see ytmusic.radio_songs); a song suggested by more
seeds ranks higher. Songs already in the library (same video ID, or same artist and
title once normalized) are left out. The rest is split in two rows: songs of artists
already in the library, and songs of new artists. A new artist's song needs at least
two seeds (one seed alone brings dubs in other languages, covers…), and a song shows
once on the page, in its best ranked version.

Children's music (KidsMusic) has its own seeds and its own row: played every day in a home
with a baby, it would otherwise fill the rows of the grown-ups.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace

from .catalog import Song

SEED_COUNT = 10
KIDS_SEED_COUNT = 5
ROW_SIZE = 20
MAX_PER_ARTIST = 2  # per row, so a single artist does not fill it
MIN_SEEDS_NEW_ARTIST = 2
SAME_SONG_MAX_GAP = 2  # seconds

_BRACKETS_RE = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_FEATURING_RE = re.compile(r"\s(feat|ft|featuring)\.?\s.*$")
_NON_WORD_RE = re.compile(r"[\W_]+")  # letters of any script and digits are kept


@dataclass(frozen=True)
class Library:
    """What the library already holds, normalized (see normalize)."""

    video_ids: set[str]
    song_keys: set[str]
    artists: set[str]


def normalize(text: str) -> str:
    """Lowercase, no accents, no (...) / [...] / featuring, words split by single spaces."""
    text = _FEATURING_RE.sub("", _BRACKETS_RE.sub(" ", _unaccented(text)))
    return _NON_WORD_RE.sub(" ", text).strip()


def _unaccented(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in text if not unicodedata.combining(char))


def song_key(artist: str, title: str) -> str:
    """Return the key that matches the same song written differently."""
    return f"{normalize(artist)}|{normalize(title)}"


def same_song(
    artist: str,
    title: str,
    duration: float,
    other_artist: str,
    other_title: str,
    other_duration: float,
) -> bool:
    """Return True for the same recording: same artist and title, lengths within a few seconds.

    A live, a reprise or a short single version has the same title once normalized but
    another length, so it is not the same song.
    """
    return (
        song_key(artist, title) == song_key(other_artist, other_title)
        and abs(duration - other_duration) <= SAME_SONG_MAX_GAP
    )


class KidsMusic:
    """Children's music, known by artist names or words found in the artist or the title."""

    def __init__(self, names: Iterable[str]) -> None:
        self._names = [words for name in names if (words := self._words(name)).strip()]

    def has(self, artist: str, title: str) -> bool:
        texts = (self._words(artist), self._words(title))
        return any(name in text for name in self._names for text in texts)

    def split(
        self, plays: list[tuple[str, str]]
    ) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
        """Return the (artist, title) plays that are not children's music, then those that are."""
        kids = [play for play in plays if self.has(*play)]
        return [play for play in plays if play not in kids], kids

    @staticmethod
    def _words(text: str) -> str:
        """Whole words between spaces; the (...) are kept: "Meunier, tu dors (Comptine)"."""
        return f" {_NON_WORD_RE.sub(' ', _unaccented(text)).strip()} "


def with_heard(library: Library, plays: list[tuple[str, str]]) -> Library:
    """Return the library plus the songs heard lately: they are known, and so are their artists.

    plays are (artist, title). A played song is only copied to the library on ♥, so without
    this a song just heard (each seed starts its own radio) comes back as a discovery.
    """
    heard = [(artist, title) for artist, title in plays if normalize(artist)]
    return Library(
        video_ids=library.video_ids,
        song_keys=library.song_keys | {song_key(artist, title) for artist, title in heard},
        artists=library.artists | {normalize(artist) for artist, _ in heard},
    )


def pick_seeds(plays: list[tuple[str, str]], count: int = SEED_COUNT) -> list[tuple[str, str]]:
    """Return (artist, title) seeds, newest first, one per artist; plays are newest first."""
    seeds: list[tuple[str, str]] = []
    artists: set[str] = set()
    for artist, title in plays:
        artist_key = normalize(artist)
        if not artist_key or not title or artist_key in artists:
            continue
        artists.add(artist_key)
        seeds.append((artist, title))
        if len(seeds) == count:
            break
    return seeds


def rank(radios: list[list[Song]], library: Library) -> tuple[list[Song], list[Song]]:
    """Return (songs of known artists, songs of new artists), best first.

    radios holds the official songs of one seed's radio (Catalog.radio) per seed.
    """
    score: Counter[str] = Counter()
    songs: dict[str, Song] = {}  # by song key, first one seen
    for radio in radios:
        in_radio: set[str] = set()  # a song counts once per seed, even listed twice
        for song in radio:
            key = song_key(song.artist, song.title)
            if song.video_id in library.video_ids or key in library.song_keys or key in in_radio:
                continue
            in_radio.add(key)
            songs.setdefault(key, song)
            score[key] += 1
    known: list[Song] = []
    new: list[Song] = []
    per_artist: Counter[str] = Counter()
    titles: set[str] = set()  # one version of a song on the page
    # sorted() is stable: equal scores keep the order the radios gave
    for key in sorted(songs, key=lambda key: -score[key]):
        song = songs[key]
        artist, title = normalize(song.artist), normalize(song.title)
        known_artist = artist in library.artists
        row = known if known_artist else new
        if (
            (known_artist or score[key] >= MIN_SEEDS_NEW_ARTIST)
            and (not title or title not in titles)
            and per_artist[artist] < MAX_PER_ARTIST
            and len(row) < ROW_SIZE
        ):
            row.append(song)
            per_artist[artist] += 1
            titles.add(title)
    return known, new


def rank_kids(radios: list[list[Song]], library: Library) -> list[Song]:
    """Return the children's songs not in the library, best first.

    Every artist counts as known: one seed is enough, few children's songs are heard.
    """
    artists = {normalize(song.artist) for radio in radios for song in radio}
    return rank(radios, replace(library, artists=artists))[0]
