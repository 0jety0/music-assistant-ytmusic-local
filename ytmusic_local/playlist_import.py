"""Import a YouTube Music playlist into the library, once, when it gets a ♥.

Every song is downloaded (through the audio cache) and copied into the library folder,
then the playlist is written as an .m3u file. Then ``on_done`` runs (the provider removes
the YouTube playlist from the library, so only the local copy is left). Nothing runs on
its own: to fetch the playlist's new songs later, ♥ it again (songs already in the
library are skipped without a download).

The pending file is the queue: an import stays in it until it ends, so an import cut by
a restart resumes, and removing the playlist from the library before the end stops it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

from .audio import AudioSource, CachedAudio
from .catalog import Catalog, Song

_LOGGER = logging.getLogger(__name__)

_MAX_SONGS = 500
_PAUSE_BETWEEN_SONGS = 2.0  # seconds, stay polite with YouTube
_RESCAN_EVERY = 10  # songs


@dataclass(frozen=True, slots=True)
class Job:
    playlist_id: str
    name: str


class SongLibrary(Protocol):
    """The music folder (library_export.LibraryFolder)."""

    def find(self, video_id: str) -> Path | None: ...
    def copy(self, song: Song, audio: CachedAudio, check_duration: bool = True) -> Path | None: ...
    def write_playlist(self, name: str, tracks: list[Path]) -> Path: ...


class PlaylistImporter:
    """Imports the pending playlists one at a time, one song at a time."""

    def __init__(
        self,
        catalog: Catalog,
        audio: AudioSource,
        library: SongLibrary,
        pending_file: Path,
        rescan: Callable[[], Awaitable[None]],
        on_done: Callable[[Job], Awaitable[None]],
        pause: float = _PAUSE_BETWEEN_SONGS,
    ) -> None:
        self._catalog = catalog
        self._audio = audio
        self._library = library
        self._pending_file = pending_file
        self._rescan = rescan
        self._on_done = on_done
        self._pause = pause
        self._wake = asyncio.Event()
        self._worker: asyncio.Task[None] | None = None

    def start(self) -> None:
        """Import in the background: what is pending now (a restart cut it), then what comes."""
        self._worker = asyncio.create_task(self._work())

    def stop(self) -> None:
        """Stop importing: the current import stays pending, resumed at the next start."""
        if self._worker:
            self._worker.cancel()

    def add(self, job: Job) -> None:
        pending = self._pending()
        if job.playlist_id not in pending:
            pending[job.playlist_id] = asdict(job)
            self._save(pending)
            _LOGGER.info("Playlist import queued: %s (%d pending)", job.name, len(pending))
        self._wake.set()

    def cancel(self, playlist_id: str) -> None:
        """Stop this import before its next song; the songs already copied stay."""
        pending = self._pending()
        if pending.pop(playlist_id, None):
            self._save(pending)

    async def run_pending(self) -> None:
        """Import every pending playlist, the oldest first, until none is left."""
        while pending := self._pending():
            job = Job(**next(iter(pending.values())))
            try:
                if await self._import(job):
                    await self._rescan()
                    await self._on_done(job)
            except Exception:  # one bad import must not stop the others
                _LOGGER.exception("Import of playlist %s failed (♥ it again to retry)", job.name)
            self.cancel(job.playlist_id)

    async def _work(self) -> None:
        while True:
            await self.run_pending()
            await self._wake.wait()
            self._wake.clear()

    async def _import(self, job: Job) -> bool:
        """Import one playlist; False when it was cancelled before its end."""
        playlist = await asyncio.to_thread(self._catalog.playlist, job.playlist_id, _MAX_SONGS)
        paths: list[Path] = []
        for number, song in enumerate(playlist.tracks, start=1):
            if job.playlist_id not in self._pending():
                _LOGGER.info("Import of playlist %s stopped: removed from the library", job.name)
                return False
            if path := await self._import_song(song):
                paths.append(path)
            if number % _RESCAN_EVERY == 0:
                await self._rescan()  # new songs show up in Music Assistant as they arrive
        m3u = await asyncio.to_thread(self._library.write_playlist, job.name, paths)
        _LOGGER.info(
            "Playlist %s: %d/%d songs in %s", job.name, len(paths), len(playlist.tracks), m3u
        )
        return True

    async def _import_song(self, song: Song) -> Path | None:
        if known := await asyncio.to_thread(self._library.find, song.video_id):
            return known
        try:
            audio = await self._audio.get(song.video_id)
            path = await asyncio.to_thread(self._library.copy, song, audio, False)
        except Exception as err:  # noqa: BLE001 - skip this song, keep the import going
            _LOGGER.warning("Song %s skipped: %s", song.video_id, err)
            return None
        await asyncio.sleep(self._pause)
        return path

    def _pending(self) -> dict[str, dict[str, str]]:
        try:
            return json.loads(self._pending_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except ValueError:  # cut while written: start again empty rather than not load at all
            _LOGGER.warning("Pending imports unreadable, dropped: %s", self._pending_file)
            return {}

    def _save(self, pending: dict[str, dict[str, str]]) -> None:
        temp = self._pending_file.with_name(f".{self._pending_file.name}")
        temp.write_text(json.dumps(pending, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, self._pending_file)
