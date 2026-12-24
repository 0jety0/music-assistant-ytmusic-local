# YouTube Music Local for Music Assistant

**English** · [Français](README.fr.md)

A [Music Assistant](https://music-assistant.io/) provider for YouTube Music, without an account. It runs
in the official Music Assistant image, unmodified: the `ytmusic_local/` folder is mounted into the image's
providers folder, the way a Home Assistant custom component goes into `custom_components`.

## Features

- **Catalog**: search, artists (all their songs, albums and singles), albums and playlists from YouTube
  Music, without an account.
- **Whole pages for your own artists and albums**: they are linked to YouTube Music in the background, so an
  album you hold one song of shows all its songs, and an artist all of theirs. Nothing is downloaded or
  added to the library. An album is only linked when it holds the songs you have; without a sure match, its
  page stays as it is and it is searched again a month later.
- **Official songs only** in search, radio, top songs and albums: the labels' recordings, not clips or
  uploads.
- **Radio** ("Don't stop the music"): YouTube Music's radio of the song, official songs only. Started from a
  music video, it restarts from the official song.
- **Discover**: two rows on the Discover page, "Découvertes" (new songs of the artists you listen to) and
  "Nouveaux artistes", from the radios of the songs heard in the last 30 days. A new artist needs two
  seeds, a song shows once, songs heard lately are left out. Refreshed every 4 hours, their songs then
  downloaded ahead, one at a time, so a discovery plays at once.
- **Children's music apart**: it has its own Discover row, "Comptines", and does not influence the others.
  It is known by a list of artists and words you can change in the settings.
- **New releases**: the "Nouveautés" row, the latest album and single of the 30 artists with the most songs
  in the library, when they are from this year (or last year until March). Refreshed daily.
- **Explore**: YouTube Music's Explore page, in two more Discover rows, "Humeurs et moments" (moods, each a
  list of playlists) and "Classements France" (top music video playlists and artists of the moment), and
  in Browse, where "Humeurs et genres" adds the genres. In French, refreshed daily.
- **Plays from a local cache**: one yt-dlp extraction per song, about 1.8 s (AAC ~130 kb/s from YouTube's
  visionOS client, served at once; else yt-dlp's default clients, Opus, about 8 s as YouTube makes them
  wait for the pre-roll ad), the next 3 songs of the queue downloaded ahead, as are the first result of a
  search and the first song of an album you open. Past the cache size (20 GB by default), the songs played the longest ago leave it. Searching, playing or downloading ahead only ever
  fills the cache, never the music folder.
- **♥ on a song**: the first ♥ (or "Add to library") copies it into the music folder as
  `<Artist>/<Title>.m4a` (or `.opus`), tagged from YouTube Music (artists, title, album, year, cover), with
  synced lyrics from LRCLIB in `<Title>.lrc`. A song already in the library (same recording, or the same
  file moved by beets) is not copied again. Removing the ♥ later keeps the file and the track in the
  library; to delete it, use "Remove from library" (below).
- **Added to a playlist**: a song added to one of your playlists made in Music Assistant is copied the same
  way (removing it from the playlist keeps the file). Music Assistant only accepts local files in an
  `.m3u` playlist: give the song a ♥ first, it can be added a few seconds later, once copied (the music
  folder is scanned after each copy).
- **♥ on a YouTube Music playlist**: imported once into the music folder, listed in
  `<library>/Playlists/<name>.m3u`.
- **Remove from library** (a local file): moved to `<library>/.trash` and out of the `.m3u` playlists,
  purged after 30 days.
- **Covers after a move**: library images pointing to a moved file are removed every hour.
- **Music folder re-read every hour** (Music Assistant does it every 12 hours): songs tagged by beets at
  night or put back by hand show in the library, and in the smart playlists, within the hour.
- **Repairs itself**: when 3 songs in a row fail or come the slow way, a newer yt-dlp is installed and
  loaded, without a restart (every 6 hours at most).
- Videos longer than 12 minutes and live streams are not played.

## Install

Music Assistant has no folder for custom providers: it loads the folders of its own
`music_assistant/providers/`. Clone this repo on a release tag and mount the provider folder there,
read-only:

```bash
git clone --branch v1.6.0 https://github.com/0jety0/music-assistant-ytmusic-local.git music-assistant/provider
```

```yaml
services:
  music-assistant:
    image: ghcr.io/music-assistant/server:latest
    container_name: music-assistant
    restart: unless-stopped
    network_mode: host  # player discovery (Chromecast, AirPlay...)
    volumes:
      - ./music-assistant/data:/data
      - ./music-assistant/provider/ytmusic_local:/app/venv/lib/python3.14/site-packages/music_assistant/providers/ytmusic_local:ro
      - /path/to/music:/media/music
      - /path/to/cache:/media/music-assistant-youtube-cache
    environment:
      - YTMUSIC_LOCAL_LIBRARY_DIR=/media/music  # where a song given a ♥ is copied
```

Then in Music Assistant: Settings → Providers → Add → **YouTube Music Local**.

- **Music Assistant update**: as usual, pull the image. The check workflow runs the provider in each new
  official image every night and fails (GitHub mails it) when an update breaks it.
- **Provider update**: `git -C music-assistant/provider fetch --tags && git -C music-assistant/provider
  checkout vX.Y.Z`, then restart Music Assistant. Roll back: check out the previous tag.
- **The mount path holds the Python version** (`python3.14`). When Music Assistant moves to another one,
  the provider is no longer found (Music Assistant starts without it) and the check fails: change the path
  in the compose file, in `scripts/check-official-image.sh` and in both READMEs.

## Settings

| Setting | Default | |
|---|---|---|
| Library folder | `YTMUSIC_LOCAL_LIBRARY_DIR` | Where a song given a ♥ is copied; empty and no variable: no copy |
| Cache folder | `/media/music-assistant-youtube-cache` | Downloaded songs, played from there |
| Children's music | a few artists, "comptine", "berceuse" | Artists, or words of an artist name or a title |
| Cache size (MB) | 20480 | 0: no limit |
| Clear the cache | | Removes every downloaded song |

## Develop

```bash
mise run lint       # ruff, shellcheck
mise run typecheck  # pyright (all but the Music Assistant glue)
mise run test       # pytest
mise run check-ma   # the provider in the latest official image (Docker)
```

| Path | What |
|---|---|
| `ytmusic_local/catalog.py` | YouTube Music through ytmusicapi, as typed dataclasses (catalog, Explore page) |
| `ytmusic_local/audio.py` | yt-dlp download and the on-disk cache |
| `ytmusic_local/items.py` | Catalog items as Music Assistant media items |
| `ytmusic_local/provider.py` | The Music Assistant side: methods it calls, events, Discover rows, Browse |
| `ytmusic_local/discover.py` | Discover ranking, children's music (pure functions) |
| `ytmusic_local/library_links.py` | Library artists and albums found on YouTube Music by their songs |
| `ytmusic_local/shared.py` | One request for an item's details and its songs |
| `ytmusic_local/library_*.py`, `lyrics.py`, `playlist_import.py` | Library copy, index, trash, covers, lyrics, playlist import |
| `scripts/check-official-image.sh`, `check_ma_api.py` | Run the official image with the provider mounted, check the API it uses |
| `.github/workflows/check.yml` | Lint, types, tests and the image check on every push and every night; release on a tag |

## Release

1. Add the version to `CHANGELOG.md` and set it in `pyproject.toml`, then commit.
2. Tag and push: `git tag -a vX.Y.Z -m vX.Y.Z`, then push `main` with the tag (`--follow-tags`). Once the
   checks pass, the workflow publishes the GitHub release with the version's `CHANGELOG.md` section.

## Disclaimer

Personal project for a home server, provided as is. Use it in line with YouTube's Terms of Service and the
rights of the content owners.

## Credits

- [ytmusicapi](https://github.com/sigma67/ytmusicapi): YouTube Music without an account.
- [yt-dlp](https://github.com/yt-dlp/yt-dlp): audio download.
- [LRCLIB](https://lrclib.net/): lyrics.
- [Music Assistant](https://github.com/music-assistant/server): the server and its official image.
- Inspired by [giantorth/music-assistant-yt-dlp](https://github.com/giantorth/music-assistant-yt-dlp), a
  yt-dlp provider for Music Assistant.

License: [MIT](LICENSE).
