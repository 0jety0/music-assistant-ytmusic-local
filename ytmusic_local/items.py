"""YouTube Music items (catalog.py) as Music Assistant media items."""

from __future__ import annotations

from urllib.parse import quote, unquote

from music_assistant_models.enums import AlbumType, ImageType, MediaType
from music_assistant_models.media_items import (
    Album,
    Artist,
    BrowseFolder,
    ItemMapping,
    MediaItemImage,
    MediaItemMetadata,
    Playlist,
    ProviderMapping,
    Track,
    UniqueList,
)

from . import catalog
from .audio import MAX_SONG_SECONDS

_YTM = "https://music.youtube.com"
# Browse paths of the Explore page: explore, explore/<section number>, explore/<section>/<mood params>.
# Nested, so that each parent (Music Assistant's ".." and breadcrumb) is the listing above.
EXPLORE = "explore"
LISTED_MAX = 5000  # songs remembered by Items.listed_track
_ALBUM_TYPES = {
    catalog.Release.ALBUM: AlbumType.ALBUM,
    catalog.Release.SINGLE: AlbumType.SINGLE,
    catalog.Release.EP: AlbumType.EP,
}


class Items:
    """Builds the Music Assistant items of one provider instance."""

    def __init__(self, domain: str, instance_id: str) -> None:
        self._domain = domain
        self._instance_id = instance_id
        self._listed: dict[str, catalog.Song] = {}  # by video ID

    def listed_track(self, video_id: str) -> Track | None:
        """The track of an official song listed before (search, radio, album...), if any.

        Music Assistant reads a song again before playing it: this saves the request (~0.7 s).
        Official songs only: a music video has another title, artist or length on its own page.
        """
        song = self._listed.get(video_id)
        return self.track(song) if song else None

    def track(self, song: catalog.Song) -> Track:
        if song.official and song.duration:
            if len(self._listed) >= LISTED_MAX:
                self._listed.clear()
            self._listed[song.video_id] = song
        return Track(
            item_id=song.video_id,
            provider=self._instance_id,
            name=song.title or song.video_id,
            duration=song.duration,
            artists=UniqueList(self._artist_mapping(artist) for artist in song.artists),
            album=self._album_mapping(song.album) if song.album else None,
            provider_mappings={self._mapping(song.video_id, f"{_YTM}/watch?v={song.video_id}")},
            metadata=self._metadata(song.thumbnail),
        )

    def songs(self, songs: list[catalog.Song] | tuple[catalog.Song, ...]) -> list[Track]:
        """Tracks of the songs, without the videos longer than a song (compilations, live sets)."""
        return [self.track(song) for song in songs if song.duration <= MAX_SONG_SECONDS]

    def artist(self, artist: catalog.Artist) -> Artist:
        item_id = _artist_id(artist.channel_id, artist.name)
        url = f"{_YTM}/channel/{artist.channel_id}" if artist.channel_id else None
        return Artist(
            item_id=item_id,
            provider=self._instance_id,
            name=artist.name,
            provider_mappings={self._mapping(item_id, url)},
            metadata=self._metadata(artist.thumbnail, artist.description),
        )

    def album(self, album: catalog.AlbumRef, description: str | None = None) -> Album:
        return Album(
            item_id=album.browse_id,
            provider=self._instance_id,
            name=album.title,
            year=album.year,
            album_type=_ALBUM_TYPES[album.release],
            artists=UniqueList(self._artist_mapping(artist) for artist in album.artists),
            provider_mappings={self._mapping(album.browse_id, f"{_YTM}/browse/{album.browse_id}")},
            metadata=self._metadata(album.thumbnail, description),
        )

    def playlist(self, playlist: catalog.Playlist) -> Playlist:
        url = f"{_YTM}/playlist?list={playlist.playlist_id}"
        return Playlist(
            item_id=playlist.playlist_id,
            provider=self._instance_id,
            name=playlist.title,
            owner=playlist.owner or "YouTube Music",
            is_editable=False,
            provider_mappings={self._mapping(playlist.playlist_id, url)},
            metadata=self._metadata(playlist.thumbnail, playlist.description),
        )

    def section_folder(self, number: int, section: catalog.Section) -> BrowseFolder:
        return self.folder(f"{EXPLORE}/{number}", section.title)

    def mood_folder(self, section: int, mood: catalog.Mood) -> BrowseFolder:
        return self.folder(f"{EXPLORE}/{section}/{quote(mood.params, safe='')}", mood.title)

    def folder(self, path: str, name: str) -> BrowseFolder:
        """A folder of the Browse view, at <provider instance>://<path>."""
        return BrowseFolder(
            item_id=path,
            provider=self._instance_id,
            name=name,
            path=f"{self._instance_id}://{path}",
        )

    def _mapping(self, item_id: str, url: str | None) -> ProviderMapping:
        return ProviderMapping(
            item_id=item_id,
            provider_domain=self._domain,
            provider_instance=self._instance_id,
            url=url,
        )

    def _artist_mapping(self, artist: catalog.ArtistRef) -> ItemMapping:
        return ItemMapping(
            media_type=MediaType.ARTIST,
            item_id=_artist_id(artist.channel_id, artist.name),
            provider=self._instance_id,
            name=artist.name,
        )

    def _album_mapping(self, album: catalog.AlbumRef) -> ItemMapping:
        return ItemMapping(
            media_type=MediaType.ALBUM,
            item_id=album.browse_id,
            provider=self._instance_id,
            name=album.title,
            year=album.year,
        )

    def _metadata(self, thumbnail: str | None, description: str | None = None) -> MediaItemMetadata:
        if not thumbnail:
            return MediaItemMetadata(description=description)
        image = MediaItemImage(
            type=ImageType.THUMB,
            path=thumbnail,
            provider=self._instance_id,
            remotely_accessible=True,
        )
        return MediaItemMetadata(description=description, images=UniqueList([image]))


def explore_target(path: str) -> tuple[int | None, str | None]:
    """(section number, mood params) of a Browse path under "explore"; None for what it lacks."""
    parts = path.split("://", 1)[-1].split("/")
    section = int(parts[1]) if len(parts) > 1 else None
    params = unquote(parts[2]) if len(parts) > 2 else None
    return section, params


def _artist_id(channel_id: str | None, name: str) -> str:
    """Some songs credit a guest without a channel: it is known by its name (Catalog.artist)."""
    return channel_id or name
