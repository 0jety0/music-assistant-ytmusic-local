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
DEFAULT_CACHE_MAX_MB = 20 * 1024
KIDS_MUSIC = "kids_music"
DEFAULT_KIDS_MUSIC = [
    "comptine",
    "comptines",
    "berceuse",
    "berceuses",
    "Titounis",
    "Andreea's Music Box",
    "Francine Chantereau",
    "Marie Galey",
    "Les Amis de Boubi",
    "Baby Petons",
    "LumiCoco",
]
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
            key=KIDS_MUSIC,
            type=ConfigEntryType.STRING,
            label="Children's music",
            description=(
                "Artists, or words of an artist name or a title. In Discover, these songs get "
                "their own row and no longer influence the others."
            ),
            required=False,
            multi_value=True,
            default_value=list(DEFAULT_KIDS_MUSIC),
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
