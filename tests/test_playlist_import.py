"""Playlist import: a playlist given a ♥ is copied into the library, once."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fakes import FakeYouTube, FakeYTMusic

from ytmusic_local.audio import AudioCache, AudioSource, CachedAudio
from ytmusic_local.catalog import OFFICIAL, Catalog, Json, Song
from ytmusic_local.playlist_import import Job, PlaylistImporter

SONGS = ["song0000001", "song0000002", "song0000003"]
INFO = {"duration": 165, "ext": "webm"}


def track(video_id: str) -> Json:
    return {
        "videoId": video_id,
        "title": video_id,
        "videoType": OFFICIAL,
        "artists": [{"name": "Tryo"}],
    }


class FakeLibrary:
    """The music folder: copies are recorded, the playlist file written as a list."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.copied: list[str] = []
        self.playlists: dict[str, list[Path]] = {}
        self.on_copy = lambda video_id: None

    def find(self, video_id: str) -> Path | None:
        path = self.root / f"{video_id}.opus"
        return path if path.exists() else None

    def copy(self, song: Song, audio: CachedAudio, check_duration: bool = True) -> Path | None:
        self.copied.append(song.video_id)
        self.on_copy(song.video_id)
        path = self.root / f"{song.video_id}.opus"
        path.write_bytes(audio.path.read_bytes())
        return path

    def write_playlist(self, name: str, tracks: list[Path]) -> Path:
        self.playlists[name] = tracks
        return self.root / f"{name}.m3u"


class Setup:
    def __init__(self, tmp_path: Path) -> None:
        self.youtube = FakeYouTube(dict.fromkeys(SONGS, INFO))
        self.catalog = Catalog(
            FakeYTMusic(
                playlists={"PLtryo": {"title": "Tryo", "tracks": [track(v) for v in SONGS]}}
            )
        )
        self.library = FakeLibrary(tmp_path / "music")
        self.library.root.mkdir()
        self.pending = tmp_path / "imports.json"
        self.done: list[Job] = []
        self.audio = AudioSource(AudioCache(tmp_path / "cache", None), self.youtube)

    def importer(self) -> PlaylistImporter:
        async def rescan() -> None:
            return None

        async def done(job: Job) -> None:
            self.done.append(job)

        return PlaylistImporter(
            self.catalog, self.audio, self.library, self.pending, rescan, done, pause=0
        )

    def run(self, act: Callable[[PlaylistImporter], None]) -> None:
        """Do act with an importer, then import everything pending."""

        async def main() -> None:
            importer = self.importer()
            act(importer)
            await importer.run_pending()

        asyncio.run(main())


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    return Setup(tmp_path)


def test_import_copies_every_song_and_writes_the_playlist(setup: Setup) -> None:
    setup.run(lambda importer: importer.add(Job("PLtryo", "Tryo")))

    assert setup.library.copied == SONGS
    assert [path.name for path in setup.library.playlists["Tryo"]] == [f"{v}.opus" for v in SONGS]
    assert setup.done == [Job("PLtryo", "Tryo")]
    assert json.loads(setup.pending.read_text()) == {}


def test_songs_already_in_the_library_are_not_downloaded(setup: Setup) -> None:
    (setup.library.root / f"{SONGS[0]}.opus").write_bytes(b"there")

    setup.run(lambda importer: importer.add(Job("PLtryo", "Tryo")))

    assert setup.library.copied == SONGS[1:]
    assert setup.youtube.extractions == 2


def test_a_playlist_removed_during_its_import_stops_without_a_playlist_file(setup: Setup) -> None:
    importer_holder: list[PlaylistImporter] = []
    setup.library.on_copy = lambda video_id: importer_holder[0].cancel("PLtryo")

    def act(importer: PlaylistImporter) -> None:
        importer_holder.append(importer)
        importer.add(Job("PLtryo", "Tryo"))

    setup.run(act)

    assert setup.library.copied == SONGS[:1]
    assert setup.library.playlists == {}
    assert setup.done == []


def test_an_import_cut_by_a_restart_resumes(setup: Setup) -> None:
    setup.pending.write_text(json.dumps({"PLtryo": {"playlist_id": "PLtryo", "name": "Tryo"}}))

    setup.run(lambda importer: None)

    assert setup.library.copied == SONGS


def test_a_broken_pending_file_is_ignored(setup: Setup) -> None:
    setup.pending.write_text('{"PLtryo": {"playl')

    setup.run(lambda importer: importer.add(Job("PLtryo", "Tryo")))

    assert setup.library.copied == SONGS
