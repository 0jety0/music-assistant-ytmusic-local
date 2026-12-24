# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions: [Semantic Versioning](https://semver.org/).

## [1.6.0] - 2026-12-24

### Added

- The artists and albums of the library are linked to YouTube Music in the background, so their pages show
  all their songs and not only the local files. Nothing is downloaded or added to the library. Music
  Assistant's own matching comes first, then the songs held: the same album in a reissue or a "Deluxe"
  edition is found when it holds all the local songs. On a sample of the home server's library, 23
  artists of 26 and 40 albums of 50 are linked.

### Changed

- An artist shows all their official songs instead of 25, and all their albums and singles instead of the
  10 newest of each.

## [1.5.0] - 2026-12-24

### Added

- The first result of a search and the first song of an album just opened are downloaded ahead: they play
  at once. Only the last one asked is kept, half a second later, for a search typed letter by letter.
- Children's music has its own Discover row, "Comptines", and no longer influences the others. It is known
  by a list of artists and words, in the settings.
- Discover row "Nouveautés": the latest album and single of the 30 artists with the most songs in the
  library, when they are recent. Refreshed daily.
- When 3 songs in a row fail or come the slow way, a newer yt-dlp is installed and loaded, without a
  restart of Music Assistant (every 6 hours at most).

### Changed

- The cache holds 20 GB by default instead of 5. A size already set is kept.
- Opening an album, a playlist or an artist reads its page once, not twice.

### Fixed

- Albums played the music video of many songs (all of them on some albums), with the sound of the video:
  they now play the album's own recordings.

## [1.4.0] - 2026-12-24

Faster search and first play. Median of 5 songs in Music Assistant's official image: search 0.4 s
instead of 1.6 s, from the click to the audio 2.4 s instead of 4.5 s.

### Changed

- Search asks YouTube Music for songs, artists, albums and playlists at the same time, not one after
  the other.
- Music Assistant reads the song, its album and its artists again before playing it: an official song
  already listed (search, radio, album...) is no longer requested again, and an artist is read without
  its 4 MB songs playlist, now only read for its top songs.
- The audio is downloaded 4 fragments at a time.
- Old songs are removed from the cache after the new one starts, not before: with 1,700 cached songs on
  the home server, that took 0.5 to 0.8 s.

### Fixed

- A song by a plain YouTube channel, without an artist page, lost its artist ("Unable to fetch artist
  details ... not found" in the log), asked again at each play: it shows with the channel's name.
- The Discover rows were computed twice at each refresh, as the page asks for both rows at once.

## [1.3.0] - 2026-12-03

### Added

- The music folder is re-read every hour: Music Assistant does it every 12 hours only, so songs tagged by
  beets at night or put back by hand missed the library, and the smart playlists, until then. A scan only
  re-reads new and changed files.

## [1.2.0] - 2026-12-03

Only what you keep goes to the music folder: a ♥ on a song (one click is enough now) or on a YouTube Music
playlist, or a song added to one of your playlists. Everything else (search, plays, songs downloaded ahead)
stays in the cache.

### Added

- A song added to one of your playlists made in Music Assistant is copied into the music folder too (not
  the smart or generated playlists). Copies run one at a time, then the music folder is scanned, so a
  copied song shows in Music Assistant at once and can be added to an `.m3u` playlist (Music Assistant
  only accepts local files there).

### Changed

- A song is copied into the music folder on its first ♥: in Music Assistant, a ♥ on a song outside the
  library first adds it to the library, and only a second ♥ marked it favorite. Adding it to the library
  ("Add to library", or that first ♥) is now enough. Removing the ♥ later still keeps the file.
- Songs download about three times faster: about 2.5 s instead of 7.5 to 8.5 s before the first play.
  They come first from YouTube's visionOS client (AAC ~130 kb/s, remuxed to `.m4a`), served at once and
  with no JavaScript challenge, then, if that fails, from yt-dlp's default clients as before (Opus;
  YouTube makes them wait for the pre-roll ad, about 5 s). New library copies are `.m4a` files then.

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

[1.3.0]: https://github.com/0jety0/music-assistant-ytmusic-local/releases/tag/v1.3.0
[1.2.0]: https://github.com/0jety0/music-assistant-ytmusic-local/releases/tag/v1.2.0
[1.1.0]: https://github.com/0jety0/music-assistant-ytmusic-local/releases/tag/v1.1.0
[1.0.0]: https://github.com/0jety0/music-assistant-ytmusic-local/releases/tag/v1.0.0
