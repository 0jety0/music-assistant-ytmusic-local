# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions: [Semantic Versioning](https://semver.org/).

## [1.1.0] - 2026-12-02

### Added

- YouTube Music's Explore page, without an account: moods and genres (each a list of playlists) and the
  charts of the country (top music video playlists, artists of the moment), in two Discover rows,
  "Humeurs et moments" and "Classements France", and in Browse ("Humeurs et genres" adds the genres).
- The songs of the Discover rows are downloaded ahead, one at a time: a discovery plays at once instead
  of after its extraction (about 7.5 s).

### Fixed

- A guest artist credited without a channel no longer disappears from its song (Music Assistant logged
  "Unable to fetch artist details ... not found" and dropped it): it shows with its name alone.

## [1.0.0] - 2026-12-02

First version of this provider, `ytmusic_local`. It replaces the YouTube provider used before on the home
server (its versions 1.x and 2.x), rewritten around YouTube Music.

### Added

- Catalog from YouTube Music without an account (ytmusicapi): search of songs, artists, albums and
  playlists; artists with their top official songs and their real albums and singles; albums; playlists.
- Songs played from a local cache, downloaded with a single yt-dlp extraction (the songs of the previous
  provider's cache are reused). Two requests for the same song share one download; the next 3 songs of
  the queue are downloaded ahead. Past the cache size (5 GB by default), the songs played the longest ago
  leave the cache.
- ♥ on a song copies it into the library folder, tagged from YouTube Music (artists, title, album, year,
  cover), with LRCLIB lyrics. ♥ on a playlist imports it once.
- Discover rows, official radio, library trash and cover cleanup, as in the previous provider.
- The `check` workflow: lint, types, tests, then the provider in the latest official Music Assistant image,
  on every push and every night; a `vX.Y.Z` tag publishes the GitHub release.

### Removed (from the previous provider)

- YouTube Data API key, cookies and the account's playlists; live streams.

[1.1.0]: https://github.com/0jety0/music-assistant-ytmusic-local/releases/tag/v1.1.0
[1.0.0]: https://github.com/0jety0/music-assistant-ytmusic-local/releases/tag/v1.0.0
