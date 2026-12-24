"""YouTube Music catalog, read without an account.

Search, songs, artists, albums, playlists and radios come from YouTube Music's internal
API (through ytmusicapi), the one its apps use. Results become the frozen dataclasses
below, so the rest of the provider never reads raw JSON.

YouTube Music tells the labels' official recordings ("Art Tracks", video type
MUSIC_VIDEO_TYPE_ATV) apart from music videos and uploads: search, radio and top songs
keep the official ones only.
Explore reads YouTube Music's Explore page: moods and genres (each a list of playlists) and
the country's charts.
Blocking code: call it through asyncio.to_thread().
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Protocol

OFFICIAL = "MUSIC_VIDEO_TYPE_ATV"
# Country of the results. No language: "fr" empties the songs filter (ytmusicapi 1.12.3).
LOCATION = "FR"
ARTIST_SONGS = 500  # at most: YouTube Music lists about 150
ARTIST_RELEASES = 100  # at most of each kind, the newest
_SAME_LENGTH_MAX_GAP = 2  # seconds
_CHANNEL_ID_RE = re.compile(r"UC[\w-]{22}")  # YouTube channel IDs: "UC" and 22 characters
# Songs asked to a search at least: some results are not official, and a page comes anyway.
_MIN_SEARCH = 10

# ytmusicapi returns parsed JSON; it is only read in this module.
Json = dict[str, Any]


class YTMusicClient(Protocol):
    """The ytmusicapi.YTMusic methods used here."""

    def search(self, query: str, *, filter: str, limit: int) -> list[Json]: ...
    def get_watch_playlist(self, videoId: str, *, limit: int, radio: bool = False) -> Json: ...
    def get_artist(self, channelId: str) -> Json: ...
    def get_artist_albums(self, channelId: str, params: str, *, limit: int) -> list[Json]: ...
    def get_user(self, channelId: str) -> Json: ...
    def get_album(self, browseId: str) -> Json: ...
    def get_playlist(self, playlistId: str, *, limit: int) -> Json: ...


class ExploreClient(Protocol):
    """The ytmusicapi.YTMusic methods of the Explore page."""

    def get_mood_categories(self) -> dict[str, list[Json]]: ...
    def get_mood_playlists(self, params: str) -> list[Json]: ...
    def get_charts(self, country: str) -> Json: ...


class NotFound(Exception):
    """The item is not on YouTube Music, or not public."""


class Release(Enum):
    ALBUM = "Album"
    SINGLE = "Single"
    EP = "EP"


@dataclass(frozen=True, slots=True)
class ArtistRef:
    name: str
    channel_id: str | None = None


@dataclass(frozen=True, slots=True)
class AlbumRef:
    browse_id: str
    title: str
    artists: tuple[ArtistRef, ...] = ()
    year: int | None = None
    release: Release = Release.ALBUM
    thumbnail: str | None = None


@dataclass(frozen=True, slots=True)
class Song:
    video_id: str
    title: str
    artists: tuple[ArtistRef, ...] = ()
    duration: int = 0  # seconds, 0 when unknown
    album: AlbumRef | None = None
    year: int | None = None
    thumbnail: str | None = None
    official: bool = False

    @property
    def artist(self) -> str:
        """The main artist's name, "" when unknown."""
        return self.artists[0].name if self.artists else ""


@dataclass(frozen=True, slots=True)
class Releases:
    """The albums, or the singles, of an artist."""

    listed: tuple[AlbumRef, ...]  # on the artist page: 10 at most, newest first
    # The full list, when it is longer (see Catalog.artist_releases)
    browse_id: str | None = None
    params: str | None = None


@dataclass(frozen=True, slots=True)
class Artist:
    channel_id: str | None  # None: a guest credited without a channel, known by its name
    name: str
    thumbnail: str | None = None
    description: str | None = None
    songs_playlist: str | None = None
    releases: tuple[Releases, ...] = ()  # albums, then singles


@dataclass(frozen=True, slots=True)
class Album:
    ref: AlbumRef
    tracks: tuple[Song, ...] = ()
    description: str | None = None


@dataclass(frozen=True, slots=True)
class Playlist:
    playlist_id: str
    title: str
    owner: str | None = None
    thumbnail: str | None = None
    description: str | None = None
    tracks: tuple[Song, ...] = ()


@dataclass(frozen=True, slots=True)
class Mood:
    """A mood or a genre of the Explore page; its playlists are read with params."""

    title: str
    params: str


@dataclass(frozen=True, slots=True)
class Section:
    """A section of moods or genres ("Moods & moments", "Genres")."""

    title: str
    moods: tuple[Mood, ...]


@dataclass(frozen=True, slots=True)
class Charts:
    playlists: tuple[Playlist, ...]  # the country's top music videos
    artists: tuple[Artist, ...]  # most played first


class Catalog:
    """YouTube Music, without an account."""

    def __init__(self, client: YTMusicClient) -> None:
        self._client = client

    def search_songs(self, query: str, limit: int) -> list[Song]:
        """Return the official songs matching the query."""
        results = _call(self._client.search, query, filter="songs", limit=max(limit, _MIN_SEARCH))
        songs = [_song(item) for item in results]
        return [song for song in songs if song and song.official][:limit]

    def search_artists(self, query: str, limit: int) -> list[Artist]:
        return [
            Artist(item["browseId"], item.get("artist") or "", _thumbnail(item))
            for item in _call(self._client.search, query, filter="artists", limit=limit)
            if item.get("browseId")
        ][:limit]

    def search_albums(self, query: str, limit: int) -> list[AlbumRef]:
        return [
            _album_ref(item, item["browseId"])
            for item in _call(self._client.search, query, filter="albums", limit=limit)
            if item.get("browseId")
        ][:limit]

    def search_playlists(self, query: str, limit: int) -> list[Playlist]:
        return [
            Playlist(
                playlist_id=item["browseId"].removeprefix("VL"),
                title=item.get("title") or "",
                owner=item.get("author"),
                thumbnail=_thumbnail(item),
            )
            for item in _call(self._client.search, query, filter="playlists", limit=limit)
            if item.get("browseId")
        ][:limit]

    def song(self, video_id: str) -> Song:
        """Return one video: the first track of its "up next" list is the video itself."""
        tracks = _call(self._client.get_watch_playlist, video_id, limit=1).get("tracks")
        song = _song(tracks[0]) if tracks else None
        if song is None or song.video_id != video_id:
            raise NotFound(f"Video {video_id} not found on YouTube Music")
        return song

    def artist(self, channel_id: str) -> Artist:
        """Return an artist (its songs: artist_songs, all its releases: artist_releases).

        A guest credited on a song without a channel gets its name as ID (items.py): it has
        no page on YouTube Music, so it comes back with its name alone.
        """
        if not _CHANNEL_ID_RE.fullmatch(channel_id):
            return Artist(None, channel_id)
        data = self._artist_page(channel_id)
        name = data.get("name") or ""
        credit = (ArtistRef(name, channel_id),)
        return Artist(
            channel_id=channel_id,
            name=name,
            thumbnail=_thumbnail(data),
            description=data.get("description") or None,
            songs_playlist=(data.get("songs") or {}).get("browseId"),
            releases=tuple(
                Releases(
                    _album_refs(section.get("results") or [], credit),
                    section.get("browseId"),
                    section.get("params"),
                )
                for section in (data.get("albums") or {}, data.get("singles") or {})
            ),
        )

    def artist_songs(self, artist: Artist) -> list[Song]:
        """Return the official songs of an artist, the most played first."""
        if not artist.songs_playlist:
            return []
        playlist = self.playlist(artist.songs_playlist.removeprefix("VL"), ARTIST_SONGS)
        return [song for song in playlist.tracks if song.official]

    def artist_releases(self, artist: Artist) -> list[AlbumRef]:
        """Return the albums of an artist, then its singles, newest first."""
        credit = (ArtistRef(artist.name, artist.channel_id),)
        albums: list[AlbumRef] = []
        for releases in artist.releases:
            listed = releases.listed
            if releases.browse_id and releases.params:
                with contextlib.suppress(NotFound):  # else those of the page
                    listed = _album_refs(
                        _call(
                            self._client.get_artist_albums,
                            releases.browse_id,
                            params=releases.params,
                            limit=ARTIST_RELEASES,
                        ),
                        credit,
                    )
            albums.extend(listed)
        return albums

    def new_releases(self, artists: Sequence[str], since: int) -> list[AlbumRef]:
        """Return the latest album and the latest single of these artists, from that year on.

        YouTube Music gives the year only, newest first. One artist after the other (two
        requests each); an artist not found, or found under another name, is skipped.
        """
        releases = []
        for name in artists:
            try:
                found = self.search_artists(name, 1)
                if not found or found[0].name.casefold() != name.casefold():
                    continue
                artist = self.artist(found[0].channel_id or name)
            except NotFound:
                continue
            for kind in artist.releases:
                releases += [album for album in kind.listed[:1] if (album.year or 0) >= since]
        return releases

    def _artist_page(self, channel_id: str) -> Json:
        """Return the artist page, or only the name of a plain channel, which has none."""
        try:
            return _call(self._client.get_artist, channel_id)
        except NotFound as err:
            # ytmusicapi raises KeyError on another kind of page; a network error is not one.
            if not isinstance(err.__cause__, KeyError):
                raise
            return {"name": _call(self._client.get_user, channel_id).get("name")}

    def album(self, browse_id: str) -> Album:
        data = _call(self._client.get_album, browse_id)
        ref = _album_ref(data, browse_id)
        items = self._official_recordings(data.get("tracks") or [], data.get("audioPlaylistId"))
        tracks = (_song(item, album=ref) for item in items)
        return Album(ref, tuple(song for song in tracks if song), data.get("description") or None)

    def _official_recordings(self, tracks: list[Json], playlist_id: str | None) -> list[Json]:
        """Return the tracks of an album, their music videos replaced by the album's recordings.

        The album page links the music video of many songs (all of some albums), with the
        sound of the video. The album's audio playlist holds the recordings, in the same order.
        """
        if not playlist_id or all(track.get("videoType") == OFFICIAL for track in tracks):
            return tracks
        try:
            playlist = _call(self._client.get_playlist, playlist_id, limit=len(tracks))
        except NotFound:
            return tracks
        recordings = playlist.get("tracks") or []
        if len(recordings) != len(tracks):  # not song for song: which is which is not sure
            return tracks
        return [
            {**track, "videoId": recording["videoId"], "videoType": OFFICIAL}
            if _is_recording_of(recording, track)
            else track
            for track, recording in zip(tracks, recordings, strict=True)
        ]

    def playlist(self, playlist_id: str, limit: int) -> Playlist:
        data = _call(self._client.get_playlist, playlist_id, limit=limit)
        # ytmusicapi returns whole pages (100 songs), whatever the limit
        tracks = (_song(item) for item in (data.get("tracks") or [])[:limit])
        return Playlist(
            playlist_id=playlist_id,
            title=data.get("title") or playlist_id,
            owner=(data.get("author") or {}).get("name"),
            thumbnail=_thumbnail(data),
            description=data.get("description") or None,
            tracks=tuple(song for song in tracks if song),
        )

    def radio(self, video_id: str, limit: int) -> list[Song]:
        """Return the official songs of the YouTube Music radio started from this video.

        Started from a music video, the radio holds music videos only: it is then started
        again from the official song with the same artist and title (the radio's first
        track is the video itself).
        """
        tracks = self._radio(video_id, limit)
        official = [song for song in tracks if song.official]
        if not official and tracks:
            seed = tracks[0]
            song_id = self.official_song_id(seed.artist, seed.title)
            if song_id and song_id != video_id:
                official = [song for song in self._radio(song_id, limit) if song.official]
        return official[:limit]

    def official_song_id(self, artist: str, title: str) -> str | None:
        songs = self.search_songs(f"{artist} {title}", 1)
        return songs[0].video_id if songs else None

    def _radio(self, video_id: str, limit: int) -> list[Song]:
        data = _call(self._client.get_watch_playlist, video_id, limit=limit, radio=True)
        return [song for item in data.get("tracks") or [] if (song := _song(item))]


class Explore:
    """YouTube Music's Explore page, without an account."""

    def __init__(self, client: ExploreClient) -> None:
        self._client = client

    def sections(self) -> list[Section]:
        """Return the moods and the genres."""
        try:
            categories = self._client.get_mood_categories()
        except Exception as err:  # as in _call: ytmusicapi, network and JSON errors
            raise NotFound(f"Moods and genres not found on YouTube Music: {err}") from err
        return [
            Section(title, tuple(Mood(item["title"], item["params"]) for item in items))
            for title, items in categories.items()
        ]

    def mood_playlists(self, params: str) -> list[Playlist]:
        return [
            Playlist(
                playlist_id=item["playlistId"],
                title=item.get("title") or "",
                thumbnail=_thumbnail(item),
                description=item.get("description") or None,
            )
            for item in _call(self._client.get_mood_playlists, params)
            if item.get("playlistId")
        ]

    def charts(self) -> Charts:
        """Return the charts of the country (LOCATION)."""
        data = _call(self._client.get_charts, LOCATION)
        return Charts(
            playlists=tuple(
                Playlist(item["playlistId"], item.get("title") or "", thumbnail=_thumbnail(item))
                for item in data.get("videos") or []
                if item.get("playlistId")
            ),
            artists=tuple(
                Artist(item["browseId"], item.get("title") or "", _thumbnail(item))
                for item in data.get("artists") or []
                if item.get("browseId")
            ),
        )


def _call[R](method: Callable[..., R], key: str, **kwargs: Any) -> R:
    """Call ytmusicapi with an item ID or a query; any error is a NotFound for that key.

    ytmusicapi raises its own errors, network errors, and KeyError on unexpected JSON.
    """
    try:
        return method(key, **kwargs)
    except Exception as err:
        raise NotFound(f"{key!r} not found on YouTube Music: {err}") from err


# Thumbnails come at 60-226 px; the same URL serves any size.
_THUMB_SIZE_RE = re.compile(r"=w\d+-h\d+")
_THUMB_SIZE = "=w544-h544"
_DURATION_RE = re.compile(r"\d+(:\d{1,2}){1,2}")


def _song(item: Json, album: AlbumRef | None = None) -> Song | None:
    """Return the song of a track or search result, None without a video."""
    video_id = item.get("videoId")
    if not video_id:
        return None
    if album is None and isinstance(item.get("album"), dict) and item["album"].get("id"):
        album = AlbumRef(item["album"]["id"], item["album"].get("name") or "")
    return Song(
        video_id=video_id,
        title=item.get("title") or "",
        artists=_artists(item),
        duration=item.get("duration_seconds")
        or _seconds(item.get("duration") or item.get("length")),
        album=album,
        year=_year(item.get("year")),
        thumbnail=_thumbnail(item) or (album.thumbnail if album else None),
        official=item.get("videoType") == OFFICIAL,
    )


def _is_recording_of(recording: Json, track: Json) -> bool:
    gap = (recording.get("duration_seconds") or 0) - (track.get("duration_seconds") or 0)
    return (
        bool(recording.get("videoId"))
        and recording.get("videoType") == OFFICIAL
        and abs(gap) <= _SAME_LENGTH_MAX_GAP
    )


def _album_refs(items: list[Json], artists: tuple[ArtistRef, ...]) -> tuple[AlbumRef, ...]:
    """Return the releases listed for an artist: YouTube Music leaves out whose they are."""
    return tuple(
        replace(_album_ref(item, item["browseId"]), artists=artists)
        for item in items
        if item.get("browseId")
    )


def _album_ref(item: Json, browse_id: str) -> AlbumRef:
    release = item.get("type")
    return AlbumRef(
        browse_id=browse_id,
        title=item.get("title") or "",
        artists=_artists(item),
        year=_year(item.get("year")),
        release=Release(release) if release in Release._value2member_map_ else Release.ALBUM,
        thumbnail=_thumbnail(item),
    )


def _artists(item: Json) -> tuple[ArtistRef, ...]:
    return tuple(
        ArtistRef(artist["name"], artist.get("id"))
        for artist in item.get("artists") or []
        if artist.get("name")
    )


def _thumbnail(item: Json) -> str | None:
    """Return the largest thumbnail, asked at 544 px."""
    thumbnails = item.get("thumbnails") or item.get("thumbnail") or []
    if not thumbnails:
        return None
    largest = max(thumbnails, key=lambda thumb: thumb.get("width") or 0)
    return _THUMB_SIZE_RE.sub(_THUMB_SIZE, largest["url"])


def _year(value: str | int | None) -> int | None:
    return int(value) if value and str(value).isdigit() else None


def _seconds(text: str | None) -> int:
    """Return the seconds of "3:45" or "1:02:03", 0 when unknown."""
    if not text or not _DURATION_RE.fullmatch(text):
        return 0
    seconds = 0
    for part in text.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds
