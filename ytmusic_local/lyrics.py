"""Lyrics from LRCLIB, saved next to the library files.

Same lookup as Music Assistant's own LRCLIB provider (artist, title, album, duration
within 2 s), but done once at export and kept on disk, so the lyrics also work
offline and in other players:
- synced lyrics → "<track>.lrc" next to the audio file (read by Music Assistant,
  Jellyfin and most players);
- plain lyrics only → the caller writes them into the file tags.
Blocking code: call it through asyncio.to_thread().
"""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

_LOGGER = logging.getLogger(__name__)

LRCLIB_URL = "https://lrclib.net/api/get"
# LRCLIB asks clients to name themselves.
USER_AGENT = (
    "music-assistant-ytmusic-local (https://github.com/0jety0/music-assistant-ytmusic-local)"
)
_TIMEOUT = 15  # seconds


@dataclass(frozen=True)
class Lyrics:
    """Lyrics found for a track: synced (LRC) and/or plain text."""

    synced: str | None
    plain: str | None


def fetch_lyrics(artist: str, title: str, album: str | None, duration: float) -> Lyrics | None:
    """Return the track's lyrics from LRCLIB, None if unknown, instrumental or unreachable."""
    if not duration:
        return None
    query = urllib.parse.urlencode(
        {
            "artist_name": artist,
            "track_name": title,
            "album_name": album or "",
            "duration": round(duration),
        }
    )
    request = urllib.request.Request(f"{LRCLIB_URL}?{query}", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
            data = json.load(response)
    except (OSError, ValueError) as err:  # HTTPError 404 = no lyrics, an OSError too
        _LOGGER.debug("No lyrics for %s - %s: %s", artist, title, err)
        return None
    if data.get("instrumental"):
        return None
    lyrics = Lyrics(synced=data.get("syncedLyrics") or None, plain=data.get("plainLyrics") or None)
    return lyrics if lyrics.synced or lyrics.plain else None


def lrc_path(audio_path: Path) -> Path:
    """Return the sidecar lyrics file of an audio file ("Title.opus" → "Title.lrc")."""
    return audio_path.with_suffix(".lrc")


def write_lrc(audio_path: Path, synced: str) -> Path:
    """Write synced lyrics next to the audio file and return the .lrc path."""
    target = lrc_path(audio_path)
    target.write_text(synced if synced.endswith("\n") else f"{synced}\n", encoding="utf-8")
    return target
