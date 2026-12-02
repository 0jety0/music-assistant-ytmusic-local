"""Find the library file of a YouTube video, wherever it was moved.

Exported files carry their source URL in the "comment" tag. A library manager
(beets) may rename or move them (Artist/Album/Title), so "is this video already in
the library?" is answered by that tag, not by the export path; otherwise a moved
song is downloaded again the next time it is played.

Reading the tags of the whole library takes seconds on a hard disk, so the index
keeps, for each file, its modification time and video ID: a lookup only lists the
library and reads the tags of new or changed files.
Blocking code: call it through asyncio.to_thread().
"""

from __future__ import annotations

import logging
import os
import threading
import urllib.parse
from collections.abc import Callable
from pathlib import Path

from mutagen import File as MutagenFile
from mutagen import MutagenError

_LOGGER = logging.getLogger(__name__)

AUDIO_SUFFIXES = (".opus", ".m4a")
_COMMENT_KEYS = ("comment", "\xa9cmt")  # Ogg Opus, M4A


def video_id_from_url(url: str) -> str | None:
    """Return the video ID of a YouTube watch URL ("...watch?v=<id>")."""
    query = urllib.parse.urlparse(url).query
    return urllib.parse.parse_qs(query).get("v", [None])[0]


def read_video_id(path: Path) -> str | None:
    """Return the YouTube video ID found in the file's comment tag, if any."""
    try:
        audio = MutagenFile(path)
    except (MutagenError, OSError) as err:
        _LOGGER.debug("Cannot read tags of %s: %s", path, err)
        return None
    tags = (audio.tags if audio else None) or {}
    for key in _COMMENT_KEYS:
        if key in tags:
            return video_id_from_url(str(tags[key][0]))
    return None


def audio_files(library_dir: Path) -> list[Path]:
    """List the library's audio files, skipping hidden folders (.trash...)."""
    files = []
    for root, dirs, names in os.walk(library_dir):
        dirs[:] = [name for name in dirs if not name.startswith(".")]
        files.extend(Path(root) / name for name in names if name.endswith(AUDIO_SUFFIXES))
    return files


class LibraryIndex:
    """YouTube video ID → library file, kept up to date at each lookup."""

    def __init__(
        self, library_dir: Path, read_id: Callable[[Path], str | None] = read_video_id
    ) -> None:
        """Create an empty index; read_id reads one file's video ID."""
        self._library_dir = library_dir
        self._read_id = read_id
        self._files: dict[Path, tuple[float, str | None]] = {}  # path → (mtime, video ID)
        self._lock = threading.Lock()  # exports run in several threads

    def find(self, video_id: str) -> Path | None:
        """Return the library file of this video, None if it is not in the library."""
        with self._lock:
            self._refresh()
            return next((path for path, (_, vid) in self._files.items() if vid == video_id), None)

    def _refresh(self) -> None:
        files = {}
        for path in audio_files(self._library_dir):
            try:
                mtime = path.stat().st_mtime
            except OSError:  # removed while listing
                continue
            known = self._files.get(path)
            files[path] = known if known and known[0] == mtime else (mtime, self._read_id(path))
        self._files = files
