"""YouTube Music items (catalog.py) as Music Assistant media items."""

from __future__ import annotations

from music_assistant_models.enums import AlbumType, ImageType, MediaType
from music_assistant_models.media_items import (
    Album,
    Artist,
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

    def track(self, song: catalog.Song) -> Track:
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
        return Artist(
            item_id=artist.channel_id,
            provider=self._instance_id,
            name=artist.name,
            provider_mappings={
                self._mapping(artist.channel_id, f"{_YTM}/channel/{artist.channel_id}")
            },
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

    def _mapping(self, item_id: str, url: str) -> ProviderMapping:
        return ProviderMapping(
            item_id=item_id,
            provider_domain=self._domain,
            provider_instance=self._instance_id,
            url=url,
        )

    def _artist_mapping(self, artist: catalog.ArtistRef) -> ItemMapping:
        # Some songs name a guest artist without a channel: it is then known by its name only.
        return ItemMapping(
            media_type=MediaType.ARTIST,
            item_id=artist.channel_id or artist.name,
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
