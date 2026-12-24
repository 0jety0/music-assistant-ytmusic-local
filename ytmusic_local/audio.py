"""Song audio: downloaded once with yt-dlp, kept in an on-disk cache, played from there.

One yt-dlp extraction picks the audio format and downloads it, the fast way first (see
_WAYS), then the file goes to the cache: one folder per video, "<video ID>/audio.<ext>"
and "metadata.json". Past the size limit, the songs played the longest ago are removed.
Two requests for the same song share one download.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import tempfile
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Protocol, Self

_LOGGER = logging.getLogger(__name__)

MAX_SONG_SECONDS = 12 * 60  # longer videos are compilations or live sets, not songs
_VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")
_SIDECAR = "metadata.json"
PREFETCH_DELAY = 0.5  # seconds before prefetch_soon downloads, for a next call to replace it
TROUBLE_AFTER = 3  # songs in a row that missed the fast way (see _WAYS)


class AudioUnavailable(Exception):
    """The song cannot be played: unavailable, live, too long, or the download failed."""


@dataclass(frozen=True, slots=True)
class CachedAudio:
    video_id: str
    path: Path
    duration: float = 0  # seconds, 0 when unknown
    channels: int | None = None
    sample_rate: int | None = None


class YoutubeDL(Protocol):
    """The yt_dlp.YoutubeDL methods used here."""

    def __enter__(self) -> Self: ...
    def __exit__(
        self, kind: type[BaseException] | None, err: BaseException | None, tb: TracebackType | None
    ) -> None: ...
    def extract_info(self, url: str, download: bool) -> dict[str, Any] | None: ...
    def process_ie_result(self, ie_result: dict[str, Any], download: bool) -> dict[str, Any]: ...


# yt_dlp.YoutubeDL itself: builds a downloader from its options.
YoutubeDLFactory = Callable[[dict[str, Any]], YoutubeDL]


class AudioCache:
    """Downloaded songs on disk, the ones played the longest ago removed past max_bytes.

    A song's last play is the modification time of its metadata.json (touched on each hit).
    """

    def __init__(self, root: Path, max_bytes: int | None) -> None:
        self.root = root
        # Downloads go here first: on the cache's disk, so moving them into it is a rename.
        self.downloads = root / ".downloads"
        self._max_bytes = max_bytes

    def get(self, video_id: str, touch: bool = True) -> CachedAudio | None:
        """The cached song; touch=False: a lookup that does not count as a play."""
        entry = self._entry(video_id)
        try:
            meta = json.loads((entry / _SIDECAR).read_text(encoding="utf-8"))
            path = entry / meta["audio_file"]
            if path.stat().st_size == 0:
                return None
            if touch:
                os.utime(entry / _SIDECAR)
        except (OSError, ValueError, KeyError):  # not cached, or a broken entry
            return None
        return _cached_audio(video_id, path, meta)

    def add(self, video_id: str, downloaded: Path, info: dict[str, Any]) -> CachedAudio:
        """Move a finished download into the cache; metadata.json written last marks it done.

        The extension is the file's: after a remux, yt-dlp's info still has the source's.
        """
        entry = self._entry(video_id)
        entry.mkdir(parents=True, exist_ok=True)
        path = entry / f"audio{downloaded.suffix}"
        os.replace(downloaded, path)
        meta = {
            "audio_file": path.name,
            "audio_ext": downloaded.suffix.lstrip("."),
            "duration": info.get("duration"),
            "audio_channels": info.get("audio_channels"),
            "asr": info.get("asr"),
        }
        temp = entry / f".{_SIDECAR}"
        temp.write_text(json.dumps(meta), encoding="utf-8")
        os.replace(temp, entry / _SIDECAR)
        return _cached_audio(video_id, path, meta)

    def clear(self) -> int:
        """Remove every cached song; return how many. Other folders are left alone."""
        entries = self._song_folders()
        for entry in entries:
            shutil.rmtree(entry, ignore_errors=True)
        return len(entries)

    def _song_folders(self) -> list[Path]:
        return [entry for entry in self.root.glob("*") if _VIDEO_ID_RE.fullmatch(entry.name)]

    def _entry(self, video_id: str) -> Path:
        if not _VIDEO_ID_RE.fullmatch(video_id):  # the ID becomes a folder name
            raise ValueError(f"Not a YouTube video ID: {video_id!r}")
        return self.root / video_id

    def evict(self, keep: str) -> None:
        """Remove the songs played the longest ago past max_bytes, never the song to keep."""
        if not self._max_bytes:
            return
        entries = []
        for entry in self._song_folders():
            try:
                size = sum(file.stat().st_size for file in entry.glob("audio.*"))
                entries.append(((entry / _SIDECAR).stat().st_mtime, size, entry))
            except OSError:  # removed meanwhile (another download, clear), or not done yet
                continue
        total = sum(size for _, size, _ in entries)
        for _, size, entry in sorted(entries):
            if total <= self._max_bytes:
                break
            if entry.name != keep:
                shutil.rmtree(entry, ignore_errors=True)
                total -= size


def _cached_audio(video_id: str, path: Path, meta: dict[str, Any]) -> CachedAudio:
    return CachedAudio(
        video_id=video_id,
        path=path,
        duration=float(meta.get("duration") or 0),
        channels=_int(meta.get("audio_channels")),
        sample_rate=_int(meta.get("asr")),
    )


def _int(value: object) -> int | None:
    if isinstance(value, int | float):
        return int(value)
    return int(value) if isinstance(value, str) and value.isdigit() else None


# The ways to download a song, tried in order; each gives a format the library export can
# tag (.m4a or Opus in .webm). Measured on the home server, 2026-12 (yt-dlp 2026.11.23):
# - fast: the visionOS client's AAC (HLS itag 234, ~130 kb/s), remuxed to .m4a: ~1.8 s.
#   This client needs no JavaScript challenge and YouTube serves its audio at once;
# - usual (the fallback, also when YouTube answers 403 to a first try): yt-dlp's default
#   clients, Opus first (~140 kb/s). YouTube serves them only once the pre-roll ad could
#   be skipped (~5 s): ~8 s.
_WAYS: tuple[tuple[str, dict[str, Any]], ...] = (
    (
        "fast",
        {
            "format": "234",
            "extractor_args": {"youtube": {"player_client": ["visionos"]}},
            "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "m4a"}],
            # A song is 20 to 50 HLS fragments: 0.7 s one by one, 0.4 s by 4 (no better by 16).
            "concurrent_fragment_downloads": 4,
        },
    ),
    (
        "usual",
        {
            "format": "bestaudio[acodec=opus]/bestaudio[ext=m4a]/bestaudio/best",
            # 10 MiB ranges: googlevideo throttles open-ended requests to ~32 KiB/s.
            "http_chunk_size": 10 * 1024 * 1024,
        },
    ),
)


def download(
    new_ydl: YoutubeDLFactory, video_id: str, work_dir: Path
) -> tuple[Path, dict[str, Any], str]:
    """Download a song's audio into work_dir; return the file, yt-dlp's info and the way used.

    One extraction per way (see _WAYS): its info is checked (live, length), then downloaded.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    error: Exception | None = None
    for name, way in _WAYS:
        options = {
            **way,
            "outtmpl": str(work_dir / f"{video_id}.%(ext)s"),
            "logger": _LOGGER,
            "noprogress": True,
        }
        try:
            with new_ydl(options) as ydl:
                url = f"https://www.youtube.com/watch?v={video_id}"
                info = _playable(video_id, ydl.extract_info(url, download=False))
                result = ydl.process_ie_result(info, download=True)
            return Path(result["requested_downloads"][0]["filepath"]), result, name
        except AudioUnavailable:
            raise
        except Exception as err:  # noqa: BLE001 - yt-dlp raises many types; next way, then reported
            error = err
            _LOGGER.info("Download of %s the %s way failed: %s", video_id, name, err)
    raise AudioUnavailable(f"{video_id}: {error}") from error


def _playable(video_id: str, info: dict[str, Any] | None) -> dict[str, Any]:
    """Return the info of a song that can be played, else raise AudioUnavailable."""
    if not info:
        raise AudioUnavailable(f"{video_id}: no information from YouTube")
    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        raise AudioUnavailable(f"{video_id} is a live stream: not played")
    if (duration := info.get("duration") or 0) > MAX_SONG_SECONDS:
        raise AudioUnavailable(f"{video_id} lasts {duration} s, longer than a song: not played")
    return info


class AudioSource:
    """Local file of a song: from the cache, else downloaded once into it.

    on_trouble is called when several songs in a row missed the fast way: YouTube probably
    changed something, and a newer yt-dlp may handle it (assign it to new_ydl).
    """

    def __init__(
        self,
        cache: AudioCache,
        new_ydl: YoutubeDLFactory,
        on_trouble: Callable[[], None] = lambda: None,
    ) -> None:
        self.cache = cache
        self.new_ydl = new_ydl
        self._on_trouble = on_trouble
        self._missed_fast_way = 0  # songs in a row
        self._soon: asyncio.Task[Any] | None = None  # the last prefetch_soon
        self._eviction: asyncio.Task[Any] | None = None
        self._downloads: dict[str, asyncio.Task[CachedAudio]] = {}
        self._background: set[asyncio.Task[Any]] = set()  # asyncio keeps weak references

    async def get(self, video_id: str) -> CachedAudio:
        if cached := await asyncio.to_thread(self.cache.get, video_id):
            return cached
        task = self._downloads.get(video_id)
        if task is None:
            task = asyncio.create_task(self._download(video_id))
            self._downloads[video_id] = task
            task.add_done_callback(lambda _: self._downloads.pop(video_id, None))
        # shield: a caller that gives up (skipped song) does not cancel the others' download
        return await asyncio.shield(task)

    def prefetch(self, video_ids: list[str]) -> None:
        """Download these songs in the background; a failure is only logged."""
        for video_id in video_ids:
            self._run_in_background(self.get(video_id))

    def prefetch_soon(self, video_id: str) -> None:
        """Download the song the user will probably play; only the last one asked is kept.

        A search typed letter by letter asks for another first result at each step.
        """
        if self._soon:
            self._soon.cancel()
        self._soon = self._run_in_background(self._download_after_delay(video_id))

    async def _download_after_delay(self, video_id: str) -> None:
        await asyncio.sleep(PREFETCH_DELAY)
        await self.download_in_turn([video_id])

    async def download_in_turn(self, video_ids: list[str]) -> None:
        """Download these songs one at a time, so as not to hammer YouTube; failures are skipped."""
        for video_id in video_ids:
            try:
                if not await asyncio.to_thread(self.cache.get, video_id, False):
                    await self.get(video_id)
            except Exception as err:  # noqa: BLE001 - one failed song must not stop the others
                _LOGGER.debug("Download of %s skipped: %s", video_id, err)

    def close(self) -> None:
        """Cancel the background tasks and downloads (the provider unloads)."""
        for task in [*self._background, *self._downloads.values()]:
            task.cancel()

    async def _download(self, video_id: str) -> CachedAudio:
        if cached := await asyncio.to_thread(self.cache.get, video_id):
            return cached  # finished by another download meanwhile
        await asyncio.to_thread(self.cache.downloads.mkdir, parents=True, exist_ok=True)
        work = Path(await asyncio.to_thread(tempfile.mkdtemp, dir=self.cache.downloads))
        try:
            path, info, way = await asyncio.to_thread(download, self.new_ydl, video_id, work)
            self._watch_fast_way(way == _WAYS[0][0])
            audio = await asyncio.to_thread(self.cache.add, video_id, path, info)
            # Not awaited: it reads the size of every cached song, and this one is ready to play.
            if self._eviction is None or self._eviction.done():
                self._eviction = self._run_in_background(
                    asyncio.to_thread(self.cache.evict, video_id)
                )
            return audio
        except AudioUnavailable:
            self._watch_fast_way(False)
            raise
        finally:
            await asyncio.to_thread(shutil.rmtree, work, ignore_errors=True)

    def _watch_fast_way(self, used: bool) -> None:
        self._missed_fast_way = 0 if used else self._missed_fast_way + 1
        if self._missed_fast_way == TROUBLE_AFTER:
            self._missed_fast_way = 0
            self._on_trouble()

    def _run_in_background(self, coroutine: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
        task = asyncio.create_task(coroutine)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        task.add_done_callback(_log_background_error)
        return task


def _log_background_error(task: asyncio.Task[Any]) -> None:
    if not task.cancelled() and (error := task.exception()):
        _LOGGER.debug("Prefetch or cache cleanup failed: %s", error)
