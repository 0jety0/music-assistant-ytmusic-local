"""Check that Music Assistant still offers what the provider uses.

Runs inside Music Assistant's official image, with the provider folder mounted the way the
home server runs it (scripts/check-official-image.sh: every night in the check workflow,
and before the home server installs a new image). An update that renames or removes one
of these fails the check.

Also checks that the image holds the libraries of manifest.json at the pinned versions:
otherwise Music Assistant installs them with pip at every start (the venv is not kept).
"""

from __future__ import annotations

import dataclasses
import importlib.metadata
import json
import sys
from pathlib import Path

# Importing the provider checks every Music Assistant name it imports.
import music_assistant.providers.ytmusic_local.provider
from music_assistant.controllers.music.controller import MusicController
from music_assistant.controllers.music.media.albums import AlbumsController
from music_assistant.controllers.music.media.artists import ArtistsController
from music_assistant.controllers.music.media.base import MediaControllerBase
from music_assistant.controllers.music.media.playlists import PlaylistController
from music_assistant.controllers.player_queues.controller import PlayerQueuesController
from music_assistant.helpers.database import DatabaseConnection
from music_assistant.mass import MusicAssistant
from music_assistant.models.music_provider import MusicProvider
from music_assistant_models.config_entries import ConfigActionResult
from music_assistant_models.enums import EventType, PlaybackState, ProviderFeature
from music_assistant_models.event import MassEvent
from music_assistant_models.media_items import (
    BrowseFolder,
    MediaItemImage,
    Playlist,
    ProviderMapping,
    RecommendationFolder,
    Track,
)
from music_assistant_models.player_queue import PlayerQueue
from music_assistant_models.queue_item import QueueItem

# Methods called on Music Assistant objects (self.mass..., see provider.py).
METHODS = {
    MusicAssistant: ["subscribe", "get_provider"],
    MusicController: [
        "get_library_item_by_prov_id",
        "match_providers",
        "recently_played_tracks",
        "remove_item_from_library",
        "start_sync",
    ],
    MediaControllerBase: [
        "add_unclaimed_provider_mappings",
        "get_library_item",
        "iter_library_items",
    ],
    AlbumsController: ["tracks"],
    ArtistsController: ["tracks"],
    PlaylistController: ["tracks"],
    DatabaseConnection: ["update"],
    PlayerQueuesController: ["all", "get_next_item"],
    # Methods of the provider that Music Assistant calls.
    MusicProvider: [
        "get_config_entries",
        "handle_config_action",
        "get_recommendations",
        "get_recommendation_items",
        "browse",
        "get_artist_tracks",
        "get_similar_tracks",
        "library_add",
        "library_remove",
    ],
}
# Fields read or written by the provider.
FIELDS = {
    RecommendationFolder: ["item_id", "name", "subtitle", "icon", "provider"],
    BrowseFolder: ["item_id", "name", "provider", "path"],
    MediaItemImage: ["path", "provider", "remotely_accessible"],
    PlayerQueue: ["queue_id", "current_index", "state"],
    QueueItem: ["queue_item_id", "media_item"],
    ConfigActionResult: ["message"],
    # The copies (provider._on_item_saved): which event, on which song or playlist, of which
    # providers.
    MassEvent: ["event", "data"],
    Track: ["favorite", "provider_mappings"],
    Playlist: ["item_id", "provider", "name", "is_editable", "provider_mappings"],
    ProviderMapping: ["item_id", "provider_domain", "provider_instance"],
}
EVENTS = ["MEDIA_ITEM_ADDED", "MEDIA_ITEM_UPDATED", "MEDIA_ITEM_DELETED"]
FEATURES = [
    "SEARCH",
    "ARTIST_ALBUMS",
    "ARTIST_TOPTRACKS",
    "ARTIST_TRACKS",
    "SIMILAR_TRACKS",
    "RECOMMENDATIONS",
    "BROWSE",
    "LIBRARY_PLAYLISTS_EDIT",
]


def requirement_mismatches() -> list[str]:
    """Return the manifest.json requirements the image does not hold at the pinned version."""
    provider_dir = Path(music_assistant.providers.ytmusic_local.__file__).parent
    manifest = json.loads((provider_dir / "manifest.json").read_text())
    mismatches = []
    for requirement in manifest["requirements"]:
        name, version = requirement.split("==", 1)
        try:
            installed = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            installed = "nothing"
        if installed != version:
            mismatches.append(f"{requirement} in manifest.json, the image has {installed}")
    return mismatches


def main() -> int:
    missing = [
        f"{cls.__name__}.{name}"
        for cls, names in METHODS.items()
        for name in names
        if not callable(getattr(cls, name, None))
    ]
    for cls, names in FIELDS.items():
        fields = {field.name for field in dataclasses.fields(cls)}
        missing += [f"{cls.__name__}.{name} (field)" for name in names if name not in fields]
    missing += [f"EventType.{name}" for name in EVENTS if not hasattr(EventType, name)]
    missing += [] if hasattr(PlaybackState, "PLAYING") else ["PlaybackState.PLAYING"]
    missing += [
        f"ProviderFeature.{name}" for name in FEATURES if not hasattr(ProviderFeature, name)
    ]
    missing += [] if hasattr(MusicProvider, "supported_media_types") else ["supported_media_types"]
    missing += requirement_mismatches()
    if missing:
        print("The provider does not fit this Music Assistant:", *missing, sep="\n  ")
        return 1
    print("Music Assistant API and libraries used by the provider: all present.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
