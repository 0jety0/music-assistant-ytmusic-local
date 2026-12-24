"""Fakes of the external services: YouTube Music (ytmusicapi) and YouTube (yt-dlp)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType
from typing import Any, Self

from ytmusic_local.catalog import Json


@dataclass
class FakeYTMusic:
    """ytmusicapi.YTMusic with canned answers; an unknown ID raises like YouTube Music."""

    searches: dict[str, list[Json]] = field(default_factory=dict)  # filter -> results
    watch: dict[str, list[Json]] = field(default_factory=dict)  # video ID -> next tracks
    radios: dict[str, list[Json]] = field(default_factory=dict)  # video ID -> radio tracks
    artists: dict[str, Json] = field(default_factory=dict)
    users: dict[str, Json] = field(default_factory=dict)  # plain channels: no artist page
    releases: dict[str, list[Json]] = field(default_factory=dict)  # params -> all the releases
    albums: dict[str, Json] = field(default_factory=dict)
    playlists: dict[str, Json] = field(default_factory=dict)
    moods: dict[str, list[Json]] = field(default_factory=dict)  # section -> moods
    mood_playlists: dict[str, list[Json]] = field(default_factory=dict)  # params -> playlists
    charts: Json = field(default_factory=dict)

    def search(self, query: str, *, filter: str, limit: int) -> list[Json]:
        return self.searches.get(filter, [])[:limit]

    def get_watch_playlist(self, videoId: str, *, limit: int, radio: bool = False) -> Json:
        tracks = (self.radios if radio else self.watch).get(videoId)
        if tracks is None:
            raise RuntimeError("No content returned by the server.")
        return {"tracks": tracks[:limit]}

    def get_artist(self, channelId: str) -> Json:
        return self.artists[channelId]  # a plain channel fails to parse: KeyError

    def get_artist_albums(self, channelId: str, params: str, *, limit: int) -> list[Json]:
        return self.releases[params]

    def get_user(self, channelId: str) -> Json:
        return self.users[channelId]

    def get_album(self, browseId: str) -> Json:
        return self.albums[browseId]

    def get_playlist(self, playlistId: str, *, limit: int) -> Json:
        return self.playlists[playlistId]  # like ytmusicapi, a whole page whatever the limit

    def get_mood_categories(self) -> dict[str, list[Json]]:
        if not self.moods:
            raise RuntimeError("No content returned by the server.")
        return self.moods

    def get_mood_playlists(self, params: str) -> list[Json]:
        return self.mood_playlists[params]  # ytmusicapi fails to parse some genres: KeyError

    def get_charts(self, country: str) -> Json:
        return self.charts


class FakeYouTube:
    """YouTube as yt-dlp sees it: one info dict per video, a download writes the file."""

    def __init__(self, videos: dict[str, dict[str, Any]]) -> None:
        self.videos = videos
        self.extractions = 0
        self.failures = 0  # extractions failing before the next one succeeds
        self.options: list[dict[str, Any]] = []  # of each downloader built
        self.running = 0  # extractions under way
        self.most_running = 0  # most extractions under way at the same time

    def __call__(self, options: dict[str, Any]) -> FakeYoutubeDL:
        self.options.append(options)
        return FakeYoutubeDL(self, options)


class FakeYoutubeDL:
    def __init__(self, youtube: FakeYouTube, options: dict[str, Any]) -> None:
        self.youtube = youtube
        self.options = options

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, err: BaseException | None, tb: TracebackType | None
    ) -> None:
        return None

    def extract_info(self, url: str, download: bool) -> dict[str, Any] | None:
        youtube = self.youtube
        youtube.extractions += 1
        youtube.running += 1
        youtube.most_running = max(youtube.most_running, youtube.running)
        try:
            time.sleep(0.01)  # long enough for downloads started together to overlap
            return self._extract(url)
        finally:
            youtube.running -= 1

    def _extract(self, url: str) -> dict[str, Any] | None:
        if self.youtube.failures:
            self.youtube.failures -= 1
            raise RuntimeError("HTTP Error 403: Forbidden")
        video_id = url.rsplit("=", 1)[-1]
        if video_id not in self.youtube.videos:
            raise RuntimeError("Video unavailable")
        return {"id": video_id, **self.youtube.videos[video_id]}

    def process_ie_result(self, ie_result: dict[str, Any], download: bool) -> dict[str, Any]:
        # Like yt-dlp, a remux (FFmpegExtractAudio) changes the file, not the top-level "ext".
        ext = next(
            (
                pp["preferredcodec"]
                for pp in self.options.get("postprocessors", ())
                if pp["key"] == "FFmpegExtractAudio"
            ),
            ie_result["ext"],
        )
        path = Path(self.options["outtmpl"].replace("%(ext)s", ext))
        path.write_bytes(b"audio" * 100)
        return {**ie_result, "requested_downloads": [{"filepath": str(path)}]}
