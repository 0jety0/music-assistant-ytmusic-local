"""YouTube Music Local: YouTube Music without an account, with a local copy on ♥."""

from __future__ import annotations

from typing import TYPE_CHECKING

from music_assistant_models.enums import ProviderFeature

if TYPE_CHECKING:
    from music_assistant.mass import MusicAssistant
    from music_assistant.models import ProviderInstanceType
    from music_assistant_models.config_entries import ProviderConfig
    from music_assistant_models.provider import ProviderManifest

SUPPORTED_FEATURES = {
    ProviderFeature.SEARCH,
    ProviderFeature.ARTIST_ALBUMS,
    ProviderFeature.ARTIST_TOPTRACKS,
    ProviderFeature.ARTIST_TRACKS,
    ProviderFeature.SIMILAR_TRACKS,
    ProviderFeature.RECOMMENDATIONS,  # Discover rows
    ProviderFeature.BROWSE,  # YouTube Music's Explore page: moods, genres, charts
    ProviderFeature.LIBRARY_PLAYLISTS_EDIT,  # ♥ on a playlist imports it
}


async def setup(
    mass: MusicAssistant, manifest: ProviderManifest, config: ProviderConfig
) -> ProviderInstanceType:
    # Imported here: the Music Assistant server only exists in its image, the tests import
    # the other modules without it.
    from .provider import YTMusicLocalProvider

    return YTMusicLocalProvider(mass, manifest, config, SUPPORTED_FEATURES)
