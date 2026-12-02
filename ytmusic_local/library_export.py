"""Copy YouTube Music songs into a music library folder, tagged (♥ and playlist imports).

Layout: ``<library>/<Artist>/<Title>.opus`` (or ``.m4a``), with the song's artists, title,
album, year and cover from YouTube Music, and its YouTube URL in the comment tag.
Blocking code: call it through asyncio.to_thread().
"""

from __future__ import annotations

import base64
import io
import logging
import os
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

from mutagen.flac import Picture
from mutagen.mp4 import MP4, MP4Cover
from mutagen.oggopus import OggOpus
from PIL import Image

from .audio import MAX_SONG_SECONDS, CachedAudio
from .catalog import Song
from .library_index import LibraryIndex
from .library_trash import PLAYLISTS_DIR_NAME
from .lyrics import Lyrics, fetch_lyrics, write_lrc

_LOGGER = logging.getLogger(__name__)

# Characters not allowed in file names on common filesystems (and SMB shares).
_UNSAFE_CHARS_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_MAX_NAME_LENGTH = 120
_COVER_TIMEOUT = 15  # seconds
# A track given a ♥ is exported only if it lasts like a song.
_MIN_SONG_SECONDS = 60


def safe_name(name: str) -> str:
    """Return a file/folder name safe for any filesystem."""
    cleaned = _UNSAFE_CHARS_RE.sub("_", name).strip(" .")
    return cleaned[:_MAX_NAME_LENGTH].rstrip(" .") or "Unknown"


def canonical_artist(library_dir: Path, artist: str) -> str:
    """Return the artist name to use, reusing an existing folder whatever its case.

    "orelsan", "OrelSan" and "Orelsan" must end up in one folder. An all-lowercase
    name (often a channel handle) is title-cased when no folder exists yet.
    """
    wanted = safe_name(artist).casefold()
    if library_dir.is_dir():
        for child in library_dir.iterdir():
            if child.is_dir() and child.name.casefold() == wanted:
                return child.name
    return artist.title() if artist == artist.lower() else artist


def export_to_library(
    library_dir: Path, song: Song, audio: CachedAudio, check_duration: bool = True
) -> Path | None:
    """Copy one song into the library. Return its path, or None if skipped.

    Layout: <library>/<Artist>/<Title>.<ext>. A video already in the library (found by
    its URL tag, even if beets moved the file since) is not exported again.

    :param check_duration: Skip what does not last like a song (♥); a playlist import
        takes what the user picked.
    """
    duration = audio.duration or song.duration
    if check_duration and not _MIN_SONG_SECONDS <= duration <= MAX_SONG_SECONDS:
        # Promo clips, intros, live sets: playable, but not library material.
        _LOGGER.debug("%s lasts %ss, not a song: not exported", song.video_id, duration)
        return None
    ext = _EXTENSIONS.get(audio.path.suffix.lstrip("."))
    if not ext:
        _LOGGER.debug("Unsupported format %s for %s", audio.path.suffix, song.video_id)
        return None
    if existing := find_in_library(library_dir, song.video_id):
        return existing  # already exported, maybe moved since (beets)
    artists = [canonical_artist(library_dir, artist.name) for artist in song.artists] or ["Unknown"]
    title = song.title or song.video_id
    target = library_dir / safe_name(artists[0]) / f"{safe_name(title)}.{ext}"
    if target.exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.part")
    try:
        if ext == "opus":
            _remux_to_ogg(audio.path, temp)
        else:
            shutil.copyfile(audio.path, temp)
        lyrics = fetch_lyrics(artists[0], title, song.album.title if song.album else None, duration)
        tags = library_tags(song, artists, lyrics)
        cover = _download_cover(song.thumbnail)
        if ext == "opus":
            _tag_opus(temp, tags, cover)
        else:
            _tag_m4a(temp, tags, cover)
        temp.replace(target)
        _match_owner(library_dir, target)
        if lyrics and lyrics.synced:
            _match_owner(library_dir, write_lrc(target, lyrics.synced))
    finally:
        temp.unlink(missing_ok=True)
    return target


_EXTENSIONS = {"webm": "opus", "m4a": "m4a"}  # cache file → library file


def library_tags(song: Song, artists: list[str], lyrics: Lyrics | None) -> dict[str, Any]:
    """Return the tags of a library file; artists are the folder-matched names."""
    album = song.album.title if song.album else None
    return {
        "artist": artists,
        "title": song.title or song.video_id,
        "album": album,
        # Without it, Music Assistant files the album under "Various Artists".
        "albumartist": artists[0] if album else None,
        "date": str(song.year) if song.year else None,
        "url": f"https://www.youtube.com/watch?v={song.video_id}",
        # Synced lyrics go to a .lrc file; plain ones only exist in the tags.
        "lyrics": lyrics.plain if lyrics and not lyrics.synced else None,
    }


def _remux_to_ogg(source: Path, target: Path) -> None:
    """WebM → Ogg container, audio copied as is (no re-encoding)."""
    subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(source), "-vn", "-c:a", "copy"]
        + ["-map_metadata", "-1", "-f", "ogg", str(target)],
        check=True,
        capture_output=True,
    )


class LibraryFolder:
    """The music folder: find a song, copy one, write a playlist (blocking)."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def find(self, video_id: str) -> Path | None:
        return find_in_library(self.root, video_id)

    def copy(self, song: Song, audio: CachedAudio, check_duration: bool = True) -> Path | None:
        return export_to_library(self.root, song, audio, check_duration)

    def write_playlist(self, name: str, tracks: list[Path]) -> Path:
        return write_m3u(self.root, name, tracks)


def find_in_library(library_dir: Path, video_id: str) -> Path | None:
    """Return the library file of this video, wherever it was moved since (beets)."""
    return _library_index(library_dir).find(video_id)


_INDEXES: dict[Path, LibraryIndex] = {}  # one per library folder, kept between exports


def _library_index(library_dir: Path) -> LibraryIndex:
    return _INDEXES.setdefault(library_dir, LibraryIndex(library_dir))


def write_m3u(library_dir: Path, name: str, tracks: list[Path]) -> Path:
    """Write <library>/Playlists/<name>.m3u with paths relative to that folder."""
    playlist_dir = library_dir / PLAYLISTS_DIR_NAME
    playlist_dir.mkdir(parents=True, exist_ok=True)
    target = playlist_dir / f"{safe_name(name)}.m3u"
    lines = ["#EXTM3U", *(os.path.relpath(track, playlist_dir) for track in tracks)]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _match_owner(library_dir, target)
    return target


def _match_owner(library_dir: Path, target: Path) -> None:
    """Give new folders and the file to the library owner (MA runs as root)."""
    owner = library_dir.stat()
    path = target
    while path != library_dir:
        os.chown(path, owner.st_uid, owner.st_gid)
        path = path.parent


def _download_cover(url: str | None) -> bytes | None:
    """Return the thumbnail as JPEG bytes, or None (a missing cover is not an error)."""
    if not url:
        return None
    try:
        with urllib.request.urlopen(url, timeout=_COVER_TIMEOUT) as response:
            return to_jpeg(response.read())
    except OSError as err:  # PIL's UnidentifiedImageError is an OSError too
        _LOGGER.debug("Cover download failed (%s): %s", url, err)
        return None


def to_jpeg(data: bytes) -> bytes:
    """Return the image as JPEG: YouTube thumbnails are often WebP, which Music
    Assistant cannot read from an embedded cover (it decodes covers as MJPEG)."""
    if data[:3] == b"\xff\xd8\xff":
        return data
    with Image.open(io.BytesIO(data)) as image:
        out = io.BytesIO()
        image.convert("RGB").save(out, format="JPEG", quality=90)
        return out.getvalue()


def _tag_opus(path: Path, tags: dict[str, Any], cover: bytes | None) -> None:
    """Write Vorbis comments (and embedded cover) to an Ogg Opus file."""
    audio = OggOpus(path)
    for key in ("artist", "title", "album", "albumartist", "date", "lyrics"):
        if tags[key]:
            audio[key] = tags[key]  # a list gives one tag per artist
    audio["comment"] = tags["url"]
    if cover:
        picture = Picture()
        picture.type = 3  # front cover
        picture.mime = "image/jpeg"
        picture.data = cover
        audio["metadata_block_picture"] = base64.b64encode(picture.write()).decode("ascii")
    audio.save()


def _tag_m4a(path: Path, tags: dict[str, Any], cover: bytes | None) -> None:
    """Write iTunes-style tags (and embedded cover) to an M4A file."""
    audio = MP4(path)
    for key, atom in (
        ("artist", "\xa9ART"),
        ("title", "\xa9nam"),
        ("album", "\xa9alb"),
        ("albumartist", "aART"),
        ("date", "\xa9day"),
        ("lyrics", "\xa9lyr"),
    ):
        if tags[key]:
            value = tags[key]
            audio[atom] = value if isinstance(value, list) else [value]
    audio["\xa9cmt"] = [tags["url"]]
    if cover:
        audio["covr"] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
    audio.save()
