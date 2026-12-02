"""Settings of the provider, on its page in Music Assistant."""

from __future__ import annotations

from music_assistant_models.config_entries import ConfigEntry
from music_assistant_models.enums import ConfigEntryType

LIBRARY_DIR = "library_dir"
# Used when the setting is empty, e.g. set in docker-compose.yml.
LIBRARY_DIR_ENV = "YTMUSIC_LOCAL_LIBRARY_DIR"
CACHE_DIR = "cache_dir"
DEFAULT_CACHE_DIR = "/media/music-assistant-youtube-cache"
CACHE_MAX_MB = "cache_max_mb"
DEFAULT_CACHE_MAX_MB = 5 * 1024
CLEAR_CACHE = "clear_cache"


def entries() -> tuple[ConfigEntry, ...]:
    return (
        ConfigEntry(
            key=LIBRARY_DIR,
            type=ConfigEntryType.STRING,
            label="Library folder",
            description=(
                "A song given a ♥ is copied here as <Artist>/<Title>, tagged, with its cover "
                f"(e.g. /media/music). Empty: the {LIBRARY_DIR_ENV} variable, else no copy."
            ),
            required=False,
            default_value="",
        ),
        ConfigEntry(
            key=CACHE_DIR,
            type=ConfigEntryType.STRING,
            label="Cache folder",
            description="Downloaded songs, played from there. Use a folder on a mounted volume.",
            required=False,
            default_value=DEFAULT_CACHE_DIR,
            advanced=True,
        ),
        ConfigEntry(
            key=CACHE_MAX_MB,
            type=ConfigEntryType.INTEGER,
            label="Cache size (MB)",
            description="Past this size, the songs played the longest ago are removed. 0: no limit.",
            required=False,
            default_value=DEFAULT_CACHE_MAX_MB,
            range=(0, 1_000_000),
            advanced=True,
        ),
        ConfigEntry(
            key=CLEAR_CACHE,
            type=ConfigEntryType.ACTION,
            label="Clear the cache",
            description="Remove every downloaded song (songs copied to the library stay).",
            action=CLEAR_CACHE,
            action_label="Clear the cache",
            required=False,
            advanced=True,
        ),
    )
