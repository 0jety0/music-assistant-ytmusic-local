"""YouTube Music Local provider: the Music Assistant side.

Reads YouTube Music through catalog.Catalog and plays songs from audio.AudioSource. On top:
- ♥ on a song, or a song added to one of the user's playlists: copied into the library
  folder (library_export); everything else stays in the cache;
- ♥ on a YouTube Music playlist: imported once into the library (playlist_import);
- "Remove from library" on a local file: moved to the trash (library_trash);
- Discover rows from the songs heard lately (discover), and the new releases of the artists
  of the library;
- YouTube Music's Explore page (moods, genres, charts) in Browse and in two Discover rows;
- library images pointing to moved files removed every hour (library_images);
- the artists and albums of the library linked to YouTube Music, so their pages show all
  their songs (library_links);
- the music folder re-read every hour (Music Assistant does it every 12 hours).
"""

from __future__ import annotations

import asyncio
import importlib
import importlib.metadata
import os
import sys
import time
from collections import Counter
from collections.abc import Callable, Coroutine, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from music_assistant.controllers.cache import use_cache
from music_assistant.controllers.music.media.albums import AlbumsController
from music_assistant.controllers.music.media.artists import ArtistsController
from music_assistant.helpers.json import serialize_to_json
from music_assistant.helpers.process import check_output
from music_assistant.models.music_provider import MusicProvider
from music_assistant_models.config_entries import ConfigActionResult, ConfigEntry
from music_assistant_models.enums import (
    ContentType,
    EventType,
    MediaType,
    PlaybackState,
    StreamType,
)
from music_assistant_models.errors import MediaNotFoundError, SetupFailedError, UnplayableMediaError
from music_assistant_models.event import MassEvent
from music_assistant_models.media_items import (
    Album,
    Artist,
    AudioFormat,
    BrowseFolder,
    ItemMapping,
    MediaItemImage,
    MediaItemType,
    Playlist,
    RecommendationFolder,
    SearchResults,
    Track,
    UniqueList,
)
from music_assistant_models.streamdetails import StreamDetails

from . import catalog, config
from .audio import AudioCache, AudioSource, AudioUnavailable
from .catalog import LOCATION, Catalog, Explore, NotFound, Song
from .discover import (
    KIDS_SEED_COUNT,
    KidsMusic,
    Library,
    normalize,
    pick_seeds,
    rank,
    rank_kids,
    same_song,
    song_key,
    with_heard,
)
from .items import EXPLORE, Items, explore_target
from .library_export import LibraryFolder
from .library_images import without_missing_images
from .library_links import LocalSong, find_album, find_artist
from .library_trash import move_to_trash, purge_trash, remove_from_playlists
from .playlist_import import Job, PlaylistImporter
from .shared import SharedReads

LOCAL_FILES = "filesystem_local"
# Playlists the user makes: in Music Assistant ("builtin", also holds its generated ones, not
# editable) or .m3u files. Not the smart ones: their rules pick the songs.
USER_PLAYLIST_PROVIDERS = ("builtin", LOCAL_FILES)
DAY = 24 * 3600
PLAYLIST_SIZE = 500
PREFETCH_AHEAD = 3  # songs of the queue downloaded ahead
SHARED_READ_SECONDS = 60  # an item's details, then its songs: one request (see shared.py)
YT_DLP_UPGRADE_GAP = 6 * 3600  # seconds between two upgrades, when downloads keep failing
# Discover rows: recomputed in the background when older than DISCOVER_MAX_AGE, from the
# songs heard in the last DISCOVER_PLAYS_DAYS days.
DISCOVER_MAX_AGE = 4 * 3600
DISCOVER_PLAYS_DAYS = 30
DISCOVER_RADIO_SIZE = 25
DISCOVER_ROWS = {
    "discover_known": (
        "Découvertes",
        "Nouveaux titres d'artistes que tu écoutes",
        "mdi-music-note-plus",
    ),
    "discover_new": (
        "Nouveaux artistes",
        "Proches de ce que tu écoutes",
        "mdi-account-music-outline",
    ),
    "discover_kids": (
        "Comptines",
        "Proches de celles que tu écoutes",
        "mdi-baby-face-outline",
    ),
}
# New releases of the artists with the most songs in the library, read once a day.
RELEASES_ROW = {
    "new_releases": ("Nouveautés", "Albums et singles de tes artistes", "mdi-new-box"),
}
RELEASES_ARTISTS = 30
RELEASES_DELAY = 180  # seconds after start, so the row is ready when the page opens
# YouTube Music's Explore page: two Discover rows (Browse lists them too) and, in Browse, its
# moods and genres (paths: items.EXPLORE). Asked in French: titles only, the catalog asks for
# no language (see catalog.LOCATION).
EXPLORE_LANGUAGE = "fr"
EXPLORE_ROWS = {
    "explore_moods": ("Humeurs et moments", "Playlists de YouTube Music", "mdi-weather-night"),
    "explore_charts": ("Classements France", "Clips et artistes du moment", "mdi-chart-line"),
}
# Local artists and albums linked to YouTube Music, so their pages show all their songs.
LINK_DELAY = 300  # seconds after start, then every LINK_INTERVAL for the new ones
LINK_INTERVAL = 3600
LINK_PAUSE = 2  # seconds between two items: stay polite with YouTube Music
LINK_RETRY = 30 * DAY  # an item without a match is searched again after that
IMAGES_CLEANUP_DELAY = 120  # seconds after start, then every IMAGES_CLEANUP_INTERVAL
IMAGES_CLEANUP_INTERVAL = 3600
# Music Assistant re-reads the music folder every 12 hours only: files changed meanwhile (beets
# at night, files put back by hand) missed the library and the smart playlists until then.
MUSIC_FOLDER_RESCAN_INTERVAL = 3600  # seconds; a scan only re-reads new and changed files


class YTMusicLocalProvider(MusicProvider):
    """YouTube Music without an account, played from a local cache."""

    _catalog: Catalog
    _items: Items
    _audio: AudioSource
    _library_dir: Path | None
    _importer: PlaylistImporter | None

    async def get_config_entries(self) -> tuple[ConfigEntry, ...]:
        return config.entries()

    async def handle_config_action(self, action: str) -> ConfigActionResult | None:
        if action != config.CLEAR_CACHE:
            return None
        removed = await asyncio.to_thread(AudioCache(self._cache_dir(), None).clear)
        return ConfigActionResult(message=f"{removed} downloaded songs removed.")

    @property
    def is_streaming_provider(self) -> bool:
        return True

    @property
    def supported_media_types(self) -> set[MediaType]:
        """What search() finds. By default only the types of a synced library, this one has none.

        Music Assistant skips a provider without the type when it links the library's items.
        """
        return {MediaType.TRACK, MediaType.ARTIST, MediaType.ALBUM, MediaType.PLAYLIST}

    async def handle_async_init(self) -> None:
        yt_dlp = await self._load_yt_dlp()
        ytmusicapi = await asyncio.to_thread(importlib.import_module, "ytmusicapi")
        self._catalog = Catalog(ytmusicapi.YTMusic(location=LOCATION))
        self._explore = Explore(ytmusicapi.YTMusic(location=LOCATION, language=EXPLORE_LANGUAGE))
        self._items = Items(self.domain, self.instance_id)
        cache = AudioCache(self._cache_dir(), self._cache_max_bytes())
        await asyncio.to_thread(cache.root.mkdir, parents=True, exist_ok=True)
        self._tasks: set[asyncio.Task[Any]] = set()
        self._audio = AudioSource(
            cache, yt_dlp.YoutubeDL, on_trouble=lambda: self._spawn(self._repair_downloads())
        )
        self._shared = SharedReads(SHARED_READ_SECONDS)
        self._kids = KidsMusic(self._kids_music())
        self._linking = False  # see _link_library
        self._exported: set[str] = set()  # video IDs copied (or being copied) this session
        self._copy_lock = asyncio.Lock()
        self._discover_rows: dict[str, list[Track]] | None = None
        self._discover_time = 0.0
        self._discover_lock = asyncio.Lock()
        self._unsubscribers: list[Callable[[], None]] = []
        self._importer = None
        self._library_dir = self._configured_library_dir()
        if self._library_dir:
            await self._start_library_features(self._library_dir)
        self._spawn(
            self._run_regularly("New releases", self._read_new_releases, RELEASES_DELAY, DAY)
        )
        self._spawn(
            self._run_regularly(
                "Links to YouTube Music", self._link_library, LINK_DELAY, LINK_INTERVAL
            )
        )

    async def unload(self, is_removed: bool = False) -> None:
        if self._importer:
            self._importer.stop()
        self._audio.close()
        for unsubscribe in self._unsubscribers:
            unsubscribe()
        for task in self._tasks:
            task.cancel()
        await super().unload(is_removed)

    # --- catalog ---

    @use_cache(DAY)
    async def search(
        self, search_query: str, media_types: list[MediaType], limit: int = 5
    ) -> SearchResults:
        async def find[T](media_type: MediaType, method: Callable[[str, int], list[T]]) -> list[T]:
            if media_type not in media_types:
                return []
            return await self._read(method, search_query, limit)

        # YouTube Music searches one type per request: all at once, not one after the other
        songs, artists, albums, playlists = await asyncio.gather(
            find(MediaType.TRACK, self._catalog.search_songs),
            find(MediaType.ARTIST, self._catalog.search_artists),
            find(MediaType.ALBUM, self._catalog.search_albums),
            find(MediaType.PLAYLIST, self._catalog.search_playlists),
        )
        tracks = self._items.songs(songs)
        # Several types: a search of the user, who often plays the first result. Music
        # Assistant searches one type to match a song or an album with its library.
        if tracks and len(media_types) > 1:
            self._audio.prefetch_soon(tracks[0].item_id)
        return SearchResults(
            tracks=tracks,
            artists=[self._items.artist(artist) for artist in artists],
            albums=[self._items.album(album) for album in albums],
            playlists=[self._items.playlist(playlist) for playlist in playlists],
        )

    @use_cache(7 * DAY)
    async def get_track(self, prov_track_id: str) -> Track:
        if listed := self._items.listed_track(prov_track_id):
            return listed
        return self._items.track(await self._read(self._catalog.song, prov_track_id))

    @use_cache(7 * DAY)
    async def get_artist(self, prov_artist_id: str) -> Artist:
        return self._items.artist(await self._artist(prov_artist_id))

    @use_cache(DAY)
    async def get_artist_albums(self, prov_artist_id: str) -> list[Album]:
        artist = await self._artist(prov_artist_id)
        albums = await self._read(self._catalog.artist_releases, artist)
        return [self._items.album(album) for album in albums]

    @use_cache(DAY)
    async def get_artist_toptracks(self, prov_artist_id: str) -> list[Track]:
        """All the songs of the artist, the most played first."""
        artist = await self._artist(prov_artist_id)
        return self._items.songs(await self._read(self._catalog.artist_songs, artist))

    async def get_artist_tracks(self, prov_artist_id: str) -> list[Track]:
        return await self.get_artist_toptracks(prov_artist_id)

    @use_cache(7 * DAY)
    async def get_album(self, prov_album_id: str) -> Album:
        album = await self._album(prov_album_id)
        return self._items.album(album.ref, album.description)

    @use_cache(DAY)
    async def get_album_tracks(self, prov_album_id: str) -> list[Track]:
        album = await self._album(prov_album_id)
        tracks = [self._items.track(song) for song in album.tracks]
        for number, track in enumerate(tracks, start=1):
            track.track_number = number
        if tracks and not self._linking:  # an album just opened: often played from its first song
            self._audio.prefetch_soon(tracks[0].item_id)
        return tracks

    @use_cache(DAY)
    async def get_playlist(self, prov_playlist_id: str) -> Playlist:
        return self._items.playlist(await self._playlist(prov_playlist_id))

    @use_cache(DAY)
    async def get_playlist_tracks(self, prov_playlist_id: str, page: int = 0) -> list[Track]:
        if page > 0:  # the first page holds the whole playlist
            return []
        playlist = await self._playlist(prov_playlist_id)
        return [self._items.track(song) for song in playlist.tracks]

    async def get_similar_tracks(self, prov_track_id: str, limit: int = 25) -> list[Track]:
        """The official songs of the YouTube Music radio of this song ("Don't stop the music")."""
        return self._items.songs(await self._read(self._catalog.radio, prov_track_id, limit))

    # Music Assistant asks for the details of an item, then for its songs or albums: the
    # same page of YouTube Music, read once.
    async def _artist(self, channel_id: str) -> catalog.Artist:
        return await self._shared.get(
            f"artist {channel_id}", lambda: self._read(self._catalog.artist, channel_id)
        )

    async def _album(self, browse_id: str) -> catalog.Album:
        return await self._shared.get(
            f"album {browse_id}", lambda: self._read(self._catalog.album, browse_id)
        )

    async def _playlist(self, playlist_id: str) -> catalog.Playlist:
        return await self._shared.get(
            f"playlist {playlist_id}",
            lambda: self._read(self._catalog.playlist, playlist_id, PLAYLIST_SIZE),
        )

    async def _read[**P, T](self, method: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
        """Run a blocking catalog method; an unknown item is a MediaNotFoundError."""
        try:
            return await asyncio.to_thread(method, *args, **kwargs)
        except NotFound as err:
            raise MediaNotFoundError(str(err)) from err

    # --- playback ---

    async def get_stream_details(self, item_id: str, media_type: MediaType) -> StreamDetails:
        try:
            audio = await self._audio.get(item_id)
        except (AudioUnavailable, ValueError, OSError) as err:
            raise UnplayableMediaError(str(err)) from err
        try:
            self._audio.prefetch(self._upcoming_songs())
        except Exception as err:  # noqa: BLE001 - a prefetch never fails a song that is ready
            self.logger.debug("No prefetch: %s", err)
        audio_format = AudioFormat(
            content_type=ContentType.try_parse(audio.path.suffix.lstrip("."))
        )
        if audio.channels:
            audio_format.channels = audio.channels
        if audio.sample_rate:
            audio_format.sample_rate = audio.sample_rate
        return StreamDetails(
            provider=self.instance_id,
            item_id=item_id,
            audio_format=audio_format,
            stream_type=StreamType.LOCAL_FILE,
            path=str(audio.path),
            duration=int(audio.duration) or None,
            can_seek=True,
            allow_seek=True,
        )

    def _upcoming_songs(self) -> list[str]:
        """Video IDs of this provider's next songs in the queues being played."""
        queues = self.mass.player_queues
        upcoming: list[str] = []
        for queue in queues.all():
            if queue.state != PlaybackState.PLAYING:
                continue
            # QueueItem.index is not filled in (MA 2.10): walk the queue by item ID.
            position: int | str | None = queue.current_index
            for _ in range(PREFETCH_AHEAD):
                if position is None or not (item := queues.get_next_item(queue.queue_id, position)):
                    break
                position = item.queue_item_id
                if (video_id := self._own_id(item.media_item)) and video_id not in upcoming:
                    upcoming.append(video_id)
        return upcoming

    def _own_id(self, item: Any) -> str | None:
        """ID of a media item (of this provider, or of the library) at this instance, if any."""
        for mapping in getattr(item, "provider_mappings", None) or ():
            if mapping.provider_instance == self.instance_id:
                return str(mapping.item_id)
        return None

    async def _load_yt_dlp(self) -> Any:
        """Import yt-dlp, upgraded first: YouTube changes often break the older versions."""
        await self._upgrade_yt_dlp()
        return await self._import_yt_dlp()

    async def _repair_downloads(self) -> None:
        """Several songs failed or came the slow way: load a newer yt-dlp, if there is one."""
        if time.time() - self._yt_dlp_upgrade_time < YT_DLP_UPGRADE_GAP:
            return
        version = importlib.metadata.version("yt-dlp")
        await self._upgrade_yt_dlp()
        if importlib.metadata.version("yt-dlp") == version:
            self.logger.warning("Downloads fail or are slow, and yt-dlp %s is the latest", version)
            return
        # Python keeps the loaded version: forget it, so that the import reads the new one.
        for module in list(sys.modules):
            if module.split(".", 1)[0].startswith("yt_dlp"):
                del sys.modules[module]
        importlib.invalidate_caches()
        self._audio.new_ydl = (await self._import_yt_dlp()).YoutubeDL

    async def _upgrade_yt_dlp(self) -> None:
        self._yt_dlp_upgrade_time = time.time()
        try:
            # --upgrade-package: only yt-dlp moves, not the libraries Music Assistant pins
            code, output = await check_output(
                "uv",
                "pip",
                "install",
                "--no-cache",
                "--upgrade-package",
                "yt-dlp",
                "yt-dlp[default]",
            )
            if code != 0:
                self.logger.warning("yt-dlp not upgraded: %s", output.decode()[-300:])
        except OSError as err:
            self.logger.warning("yt-dlp not upgraded: %s", err)

    async def _import_yt_dlp(self) -> Any:
        try:
            yt_dlp = await asyncio.to_thread(importlib.import_module, "yt_dlp")
        except ImportError as err:  # not in the image: Music Assistant retries the setup
            raise SetupFailedError("yt-dlp is not installed and could not be") from err
        self.logger.info("Using yt-dlp %s", yt_dlp.version.__version__)
        return yt_dlp

    # --- library: copies (♥, user playlists), playlist imports, trash, images ---

    async def _start_library_features(self, library_dir: Path) -> None:
        self.logger.info("Songs given a ♥ or added to a playlist are copied to %s", library_dir)
        self._importer = PlaylistImporter(
            self._catalog,
            self._audio,
            LibraryFolder(library_dir),
            Path(self.mass.storage_path) / f"{self.domain}_imports.json",
            self._rescan_library,
            self._remove_imported_playlist,
        )
        self._importer.start()
        self._unsubscribers = [
            self.mass.subscribe(self._on_item_deleted, EventType.MEDIA_ITEM_DELETED),
            self.mass.subscribe(
                self._on_item_saved, (EventType.MEDIA_ITEM_ADDED, EventType.MEDIA_ITEM_UPDATED)
            ),
        ]
        if purged := await asyncio.to_thread(purge_trash, library_dir):
            self.logger.info("%s old file(s) purged from the library trash", purged)
        self._spawn(
            self._run_regularly(
                "Library images cleanup",
                self._clean_library_images,
                IMAGES_CLEANUP_DELAY,
                IMAGES_CLEANUP_INTERVAL,
            )
        )
        self._spawn(
            self._run_regularly(
                "Music folder rescan",
                self._rescan_library,
                MUSIC_FOLDER_RESCAN_INTERVAL,
                MUSIC_FOLDER_RESCAN_INTERVAL,
            )
        )

    async def library_add(self, item: Any) -> bool:
        """♥ on a YouTube Music playlist: import its songs into the library, once."""
        if not self._importer or item.media_type != MediaType.PLAYLIST:
            return False
        self._importer.add(Job(playlist_id=item.item_id, name=item.name))
        return True

    async def library_remove(self, prov_item_id: str, media_type: MediaType) -> bool:
        """Removed before its import ended: drop the import, keep the songs already copied."""
        if self._importer and media_type == MediaType.PLAYLIST:
            self._importer.cancel(prov_item_id)
        return True

    async def _on_item_saved(self, event: MassEvent) -> None:
        """Songs kept by the user are copied to the library, even never played; they stay there.

        Kept = given a ♥, or added to one of the user's playlists. A ♥ on a song outside the
        library first adds it to the library (MEDIA_ITEM_ADDED), then marks it favorite
        (MEDIA_ITEM_UPDATED): either one is enough ("Add to library" counts as a ♥). Adding
        songs to a playlist updates the playlist (MEDIA_ITEM_UPDATED). Nothing else brings
        this provider's songs there: a search, a play or a download to the cache does not.
        Removing the ♥ or the song from the playlist keeps the file. (A ♥ on a YouTube Music
        playlist imports it: see library_add.)
        """
        item = event.data
        if isinstance(item, Playlist):
            if item.is_editable and any(
                m.provider_domain in USER_PLAYLIST_PROVIDERS for m in item.provider_mappings
            ):
                self._spawn(self._copy_playlist_songs(item))
            return
        if not isinstance(item, Track):
            return
        if not (item.favorite or event.event == EventType.MEDIA_ITEM_ADDED):
            return
        if video_ids := self._songs_to_copy([item]):
            self._spawn(self._copy_songs(video_ids))

    async def _copy_playlist_songs(self, playlist: Playlist) -> None:
        """Copy the songs of this provider that are in the user's playlist."""
        try:
            tracks = [
                item
                async for item in self.mass.music.playlists.tracks(
                    playlist.item_id, playlist.provider, force_refresh=True
                )
                if isinstance(item, Track)
            ]
        except Exception as err:  # noqa: BLE001 - tried again at the playlist's next change
            self.logger.warning("Songs of playlist %s not read: %s", playlist.name, err)
            return
        if video_ids := self._songs_to_copy(tracks):
            self.logger.info("Playlist %s: %d song(s) to copy", playlist.name, len(video_ids))
            await self._copy_songs(video_ids)

    def _songs_to_copy(self, tracks: list[Track]) -> list[str]:
        """Video IDs of these songs to copy: not a library file yet, nor copied this session."""
        video_ids = []
        for track in tracks:
            if any(m.provider_domain == LOCAL_FILES for m in track.provider_mappings):
                continue  # already a library file: no need to ask YouTube Music
            video_id = self._own_id(track)
            if video_id and video_id not in self._exported:
                self._exported.add(video_id)
                video_ids.append(video_id)
        return video_ids

    async def _copy_songs(self, video_ids: list[str]) -> None:
        """Copy these songs one at a time (stay polite with YouTube), then scan the new files.

        Music Assistant does not watch the music folder: without the scan, a copy shows only at
        the next scheduled sync, and cannot be added to an .m3u playlist until then.
        """
        copied = False
        async with self._copy_lock:
            for video_id in video_ids:
                copied |= await self._copy_to_library(video_id)
        if copied:
            await self._rescan_library()

    async def _copy_to_library(self, video_id: str) -> bool:
        """Download the song if needed, then copy it; a failure is only logged.

        Return whether a new file was written.
        """
        assert self._library_dir is not None
        library = LibraryFolder(self._library_dir)
        try:
            if await asyncio.to_thread(library.find, video_id):
                return False  # copied before, maybe moved since (beets)
            song = await asyncio.to_thread(self._catalog.song, video_id)
            if twin := await self._library_twin(song):
                self.logger.info("%s not copied: already in the library as %s", song.title, twin)
                return False
            audio = await self._audio.get(video_id)
            path = await asyncio.to_thread(library.copy, song, audio)
        except Exception as err:  # noqa: BLE001 - a copy must never break playback
            self._exported.discard(video_id)
            self.logger.warning("Copy of %s to the library failed: %s", video_id, err)
            return False
        if path:
            self.logger.info("Copied to the library: %s", path)
        return path is not None

    async def _library_twin(self, song: Song) -> str | None:
        """The library file of the same recording (see discover.same_song), if any."""
        async for track in self.mass.music.tracks.iter_library_items():
            path = next(
                (m.item_id for m in track.provider_mappings if m.provider_domain == LOCAL_FILES),
                None,
            )
            if (
                path
                and track.artists
                and same_song(
                    song.artist,
                    song.title,
                    song.duration,
                    track.artists[0].name,
                    track.name,
                    track.duration or 0,
                )
            ):
                return path
        return None

    async def _on_item_deleted(self, event: MassEvent) -> None:
        """A track removed from the library: its file goes to the trash, out of the playlists.

        Without this the file stays, and the next scan adds the track back. Only files under
        the library folder are moved, and only when no library track still uses them: Music
        Assistant also sends this event when it merges duplicates, after moving the file
        mapping to the kept track.
        """
        track = event.data
        if not self._library_dir or not isinstance(track, Track):
            return
        for mapping in track.provider_mappings:
            if (
                mapping.provider_domain != LOCAL_FILES
                or await self.mass.music.get_library_item_by_prov_id(
                    MediaType.TRACK, mapping.item_id, mapping.provider_instance
                )
            ):
                continue
            base_path = getattr(
                self.mass.get_provider(mapping.provider_instance), "base_path", None
            )
            if not base_path:
                continue
            file_path = Path(base_path) / mapping.item_id
            if trashed := await asyncio.to_thread(move_to_trash, self._library_dir, file_path):
                self.logger.info("Removed from the library, moved to the trash: %s", trashed)
                for m3u in await asyncio.to_thread(
                    remove_from_playlists, self._library_dir, file_path
                ):
                    self.logger.info("%s removed from playlist %s", file_path.name, m3u.name)

    async def _remove_imported_playlist(self, job: Job) -> None:
        """Imported: the YouTube playlist leaves the library, its local .m3u copy stays.

        Otherwise every imported playlist shows twice in Music Assistant.
        """
        item = await self.mass.music.get_library_item_by_prov_id(
            MediaType.PLAYLIST, job.playlist_id, self.instance_id
        )
        if item:
            await self.mass.music.remove_item_from_library(
                MediaType.PLAYLIST, item.item_id, recursive=False
            )

    async def _rescan_library(self) -> None:
        """Ask the local file providers to pick up the new files."""
        providers = [p.instance_id for p in self.mass.music.providers if p.domain == LOCAL_FILES]
        if providers:
            await self.mass.music.start_sync(providers=providers)

    async def _link_library(self) -> None:
        """Link the library's artists and albums to YouTube Music, those not linked yet.

        The page of a local artist or album only lists the local files until it is linked, and
        Music Assistant only searches the links when an item is refreshed by hand. A link
        downloads nothing and adds no song to the library.
        """
        linked = searched = 0
        for media_type, controller in (
            (MediaType.ARTIST, self.mass.music.artists),
            (MediaType.ALBUM, self.mass.music.albums),
        ):
            items = [item async for item in controller.iter_library_items()]
            for item in items:
                key = f"link_searched.{media_type.value}.{item.item_id}"
                if self._own_id(item) or await self.mass.cache.get(key, provider=self.instance_id):
                    continue
                self._linking = True
                try:
                    linked += await self._link(media_type, controller, str(item.item_id))
                except Exception as err:  # noqa: BLE001 - searched again at the next run
                    self.logger.debug("%s not linked: %s", item.name, err)
                else:
                    searched += 1
                    await self.mass.cache.set(
                        key, True, expiration=LINK_RETRY, provider=self.instance_id, persistent=True
                    )
                finally:
                    self._linking = False
                await asyncio.sleep(LINK_PAUSE)
        if searched:
            self.logger.info("%d of %d artists and albums linked", linked, searched)

    async def _link(
        self,
        media_type: MediaType,
        controller: ArtistsController | AlbumsController,
        item_id: str,
    ) -> bool:
        """Link one item of the library: by Music Assistant, else by the songs it holds."""
        await self.mass.music.match_providers(media_type, item_id)
        item = await controller.get_library_item(item_id)
        if self._own_id(item):
            return True
        copy = await self._find_copy(item)
        return copy is not None and bool(
            await controller.add_unclaimed_provider_mappings(item_id, copy.provider_mappings)
        )

    async def _find_copy(self, item: Artist | Album) -> Artist | Album | None:
        music = self.mass.music
        if isinstance(item, Artist):
            songs = _local_songs(await music.artists.tracks(item.item_id, "library"))
            artist = await self._read(find_artist, self._catalog, item.name, songs)
            return self._items.artist(artist) if artist else None
        songs = _local_songs(
            await music.albums.tracks(item.item_id, "library", in_library_only=True)
        )
        credited = item.artists[0].name if item.artists else ""
        album = await self._read(find_album, self._catalog, credited, item.name, songs)
        return self._items.album(album) if album else None

    async def _run_regularly(
        self,
        name: str,
        job: Callable[[], Coroutine[Any, Any, None]],
        first_delay: float,
        interval: float,
    ) -> None:
        """Run job after first_delay seconds, then every interval; a failure is only logged."""
        await asyncio.sleep(first_delay)
        while True:
            try:
                await job()
            except Exception as err:  # noqa: BLE001 - tried again at the next run
                self.logger.warning("%s failed: %s", name, err)
            await asyncio.sleep(interval)

    async def _clean_library_images(self) -> None:
        """Drop track and album images whose local file is gone (see library_images.py).

        Items are read through the library API; only their metadata column is written, so no
        other field changes and no provider is asked to sync. An album left without any
        image gets the image of its first track.
        """
        local_dirs = {
            p.instance_id: Path(p.base_path)
            for p in self.mass.music.providers
            if p.domain == LOCAL_FILES and getattr(p, "base_path", None)
        }
        if not local_dirs:
            return
        fixed: dict[str, int] = {}
        for table, controller in (
            ("tracks", self.mass.music.tracks),
            ("albums", self.mass.music.albums),
        ):
            async for item in controller.iter_library_items():
                images = list(item.metadata.images or [])
                kept = without_missing_images(images, local_dirs)
                if table == "albums" and images and not kept:
                    kept = await self._first_track_image(item.item_id, local_dirs)
                if kept != images:
                    item.metadata.images = UniqueList(kept)
                    await self.mass.music.database.update(
                        table,
                        {"item_id": int(item.item_id)},
                        {"metadata": serialize_to_json(item.metadata)},
                    )
                    fixed[table] = fixed.get(table, 0) + 1
        if fixed:
            self.logger.info("Library images pointing to moved files removed: %s", fixed)

    async def _first_track_image(
        self, album_id: str | int, local_dirs: dict[str, Path]
    ) -> list[MediaItemImage]:
        for track in await self.mass.music.albums.tracks(str(album_id), "library"):
            if images := without_missing_images(list(track.metadata.images or []), local_dirs):
                return images[:1]
        return []

    # --- Browse: YouTube Music's Explore page ---

    async def browse(self, path: str) -> Sequence[MediaItemType | ItemMapping | BrowseFolder]:
        """Music Assistant's own folders (the Discover rows), plus the moods and genres."""
        kind = path.split("://", 1)[1].split("/", 1)[0]
        if kind == EXPLORE:
            section, params = explore_target(path)
            if params is not None:
                return await self._explore_or_nothing(self._mood_playlists, params)
            if section is not None:
                return await self._explore_or_nothing(self._mood_folders, section)
            return await self._explore_or_nothing(self._section_folders)
        items = await super().browse(path)
        if kind:
            return items
        return [*items, self._items.folder(EXPLORE, "Humeurs et genres")]

    async def _explore_or_nothing[**P, T](
        self, read: Callable[P, Coroutine[Any, Any, list[T]]], *args: P.args, **kwargs: P.kwargs
    ) -> list[T]:
        """An Explore list, empty when YouTube Music fails it (some genres, network)."""
        try:
            return await read(*args, **kwargs)
        except MediaNotFoundError as err:
            self.logger.debug("Explore: %s", err)
            return []

    # Cached as lists of one Music Assistant type: the cache rebuilds them from the return type.
    @use_cache(DAY)
    async def _section_folders(self) -> list[BrowseFolder]:
        sections = await self._read(self._explore.sections)
        return [
            self._items.section_folder(number, section) for number, section in enumerate(sections)
        ]

    @use_cache(DAY)
    async def _mood_folders(self, section: int) -> list[BrowseFolder]:
        sections = await self._read(self._explore.sections)
        moods = sections[section].moods if section < len(sections) else ()
        return [self._items.mood_folder(section, mood) for mood in moods]

    @use_cache(DAY)
    async def _mood_playlists(self, params: str) -> list[Playlist]:
        playlists = await self._read(self._explore.mood_playlists, params)
        return [self._items.playlist(playlist) for playlist in playlists]

    async def _charts(self) -> list[Playlist | Artist]:
        """The top music video playlists of the country, then its artists of the moment."""
        return [*await self._chart_playlists(), *await self._chart_artists()]

    @use_cache(DAY)
    async def _chart_playlists(self) -> list[Playlist]:
        charts = await self._read(self._explore.charts)
        return [self._items.playlist(playlist) for playlist in charts.playlists]

    @use_cache(DAY)
    async def _chart_artists(self) -> list[Artist]:
        charts = await self._read(self._explore.charts)
        return [self._items.artist(artist) for artist in charts.artists]

    # --- Discover rows ---

    async def get_recommendations(self) -> list[RecommendationFolder]:
        return [
            RecommendationFolder(
                item_id=item_id, name=name, subtitle=subtitle, icon=icon, provider=self.instance_id
            )
            for item_id, (name, subtitle, icon) in (
                DISCOVER_ROWS | RELEASES_ROW | EXPLORE_ROWS
            ).items()
        ]

    async def get_recommendation_items(
        self, item_id: str
    ) -> UniqueList[MediaItemType | ItemMapping | BrowseFolder]:
        """A Discover row: computed on first use, then refreshed in the background."""
        if item_id == "explore_moods":
            return UniqueList(await self._explore_or_nothing(self._mood_folders, 0))
        if item_id == "explore_charts":
            return UniqueList(await self._explore_or_nothing(self._charts))
        if item_id == "new_releases":
            return UniqueList(await self._new_releases())
        if self._discover_rows is None:
            await self._refresh_discoveries()
        elif self._discoveries_are_old():
            self._spawn(self._refresh_discoveries())
        return UniqueList((self._discover_rows or {}).get(item_id, []))

    def _discoveries_are_old(self) -> bool:
        return time.time() - self._discover_time > DISCOVER_MAX_AGE

    async def _refresh_discoveries(self) -> None:
        """Recompute the Discover rows from the songs heard lately.

        The page asks for both rows at once: the second call waits for the first one's
        result instead of computing it again.
        """
        async with self._discover_lock:
            if not self._discoveries_are_old():
                return
            since = int(time.time()) - DISCOVER_PLAYS_DAYS * DAY
            plays = await self.mass.music.recently_played_tracks(
                limit=200, played_after_timestamp=since
            )
            heard = [(p.artists[0].name if p.artists else "", p.track.name) for p in plays]
            heard_adults, heard_kids = self._kids.split(heard)
            seeds = pick_seeds(heard_adults)
            kids_seeds = pick_seeds(heard_kids, KIDS_SEED_COUNT)
            library = with_heard(await self._library_snapshot(), heard)
            radios = await asyncio.to_thread(self._seed_radios, seeds)
            known, new = rank([self._without_kids_music(radio) for radio in radios], library)
            kids = rank_kids(await asyncio.to_thread(self._seed_radios, kids_seeds), library)
            self._discover_rows = {
                "discover_known": self._items.songs(known),
                "discover_new": self._items.songs(new),
                "discover_kids": self._items.songs(kids),
            }
            self._discover_time = time.time()
            # Downloaded ahead, so a discovery starts at once instead of after its extraction.
            songs = [track.item_id for row in self._discover_rows.values() for track in row]
            self._spawn(self._audio.download_in_turn(songs))
            self.logger.info(
                "Discoveries from %d seeds: %d songs of known artists, %d of new artists, "
                "%d children's songs",
                len(seeds) + len(kids_seeds),
                len(known),
                len(new),
                len(kids),
            )

    def _without_kids_music(self, songs: list[Song]) -> list[Song]:
        return [song for song in songs if not self._kids.has(song.artist, song.title)]

    async def _read_new_releases(self) -> None:
        await self._new_releases()

    # An old list is served at once, and read again in the background.
    @use_cache(DAY, allow_expired_cache=True)
    async def _new_releases(self) -> list[Album]:
        """The latest album and single of the artists of the library, if they are recent."""
        songs: Counter[str] = Counter()
        async for track in self.mass.music.tracks.iter_library_items():
            if track.artists and not self._kids.has(track.artists[0].name, track.name):
                songs[track.artists[0].name] += 1
        artists = [name for name, _ in songs.most_common(RELEASES_ARTISTS)]
        today = date.today()
        since = today.year if today.month > 3 else today.year - 1  # else empty every January
        releases = await self._read(self._catalog.new_releases, artists, since)
        self.logger.info("%d new releases of %d artists", len(releases), len(artists))
        return [self._items.album(release) for release in releases]

    def _seed_radios(self, seeds: list[tuple[str, str]]) -> list[list[Song]]:
        """The official radio of each seed (blocking: run in a thread)."""
        radios = []
        for artist, title in seeds:
            try:
                if video_id := self._catalog.official_song_id(artist, title):
                    radios.append(self._catalog.radio(video_id, DISCOVER_RADIO_SIZE))
            except NotFound as err:  # one failing seed must not empty the rows
                self.logger.debug("No radio for %s - %s: %s", artist, title, err)
        return radios

    async def _library_snapshot(self) -> Library:
        """The video IDs, songs and artists of the library, normalized."""
        video_ids: set[str] = set()
        song_keys: set[str] = set()
        artists: set[str] = set()
        async for track in self.mass.music.tracks.iter_library_items():
            if video_id := self._own_id(track):
                video_ids.add(video_id)
            for artist in track.artists:
                artists.add(normalize(artist.name))
                song_keys.add(song_key(artist.name, track.name))
        return Library(video_ids=video_ids, song_keys=song_keys, artists=artists)

    # --- helpers ---

    def _spawn(self, coroutine: Coroutine[Any, Any, None]) -> None:
        """Run in the background until done or unload (asyncio keeps weak task references)."""
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        task.add_done_callback(self._log_task_error)

    def _log_task_error(self, task: asyncio.Task[None]) -> None:
        if not task.cancelled() and (error := task.exception()):
            self.logger.warning("Background task failed: %s", error, exc_info=error)

    def _configured_library_dir(self) -> Path | None:
        value = self.config.get_value(config.LIBRARY_DIR) or os.environ.get(config.LIBRARY_DIR_ENV)
        return Path(str(value)) if value else None

    def _kids_music(self) -> list[str]:
        value = self.config.get_value(config.KIDS_MUSIC)
        return [str(name) for name in value] if isinstance(value, list) else []

    def _cache_dir(self) -> Path:
        return Path(str(self.config.get_value(config.CACHE_DIR) or config.DEFAULT_CACHE_DIR))

    def _cache_max_bytes(self) -> int | None:
        value = self.config.get_value(config.CACHE_MAX_MB)
        megabytes = int(str(value)) if value is not None else config.DEFAULT_CACHE_MAX_MB
        return megabytes * 1024 * 1024 or None


def _local_songs(tracks: list[Track]) -> list[LocalSong]:
    return [
        LocalSong(track.artists[0].name, track.name, track.duration or 0)
        for track in tracks
        if track.artists
    ]
