"""Find the artists and albums of the library on YouTube Music, by the songs they hold.

Music Assistant links them itself, but strictly: a reissue with another year, a "Deluxe"
edition or an album with some songs missing from the library is not the same album for it.
Here one page is enough to be sure: it holds the very songs of the library.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

from .catalog import AlbumRef, Artist, Catalog, Song
from .discover import normalize, same_song

_RESULTS = 5  # looked at in each search
_SONGS_SEARCHED = 3  # songs of an artist looked for, each one a search


class LocalSong(NamedTuple):
    artist: str
    title: str
    duration: int  # seconds


def find_album(
    catalog: Catalog, artist: str, title: str, songs: Sequence[LocalSong]
) -> AlbumRef | None:
    """Return the album with this title that holds all these songs of the library."""
    if not songs:
        return None
    for ref in catalog.search_albums(f"{artist} {title}", _RESULTS):
        if normalize(ref.title) != normalize(title):
            continue
        tracks = catalog.album(ref.browse_id).tracks
        if all(any(_same(song, track) for track in tracks) for song in songs):
            return ref
    return None


def find_artist(catalog: Catalog, name: str, songs: Sequence[LocalSong]) -> Artist | None:
    """Return the artist with this name credited on one of these songs of the library."""
    for song in songs[:_SONGS_SEARCHED]:
        for found in catalog.search_songs(f"{name} {song.title}", _RESULTS):
            if not _same(song, found):
                continue
            for credited in found.artists:
                if credited.channel_id and normalize(credited.name) == normalize(name):
                    return Artist(credited.channel_id, credited.name)
    return None


def _same(song: LocalSong, found: Song) -> bool:
    return any(
        same_song(*song, credited.name, found.title, found.duration) for credited in found.artists
    )
