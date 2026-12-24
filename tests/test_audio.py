"""Song audio: one yt-dlp extraction per song, played from the on-disk cache."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import threading
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeYouTube

from ytmusic_local import audio
from ytmusic_local.audio import AudioCache, AudioSource, AudioUnavailable, CachedAudio

VIDEO = "8sPJf8HTi18"
OTHER = "2bjk26RwjyU"
INFO: dict[str, Any] = {"duration": 165, "audio_channels": 2, "asr": 48000, "ext": "webm"}


@pytest.fixture
def youtube() -> FakeYouTube:
    return FakeYouTube({VIDEO: INFO, OTHER: INFO})


@pytest.fixture
def source(tmp_path: Path, youtube: FakeYouTube) -> AudioSource:
    return AudioSource(AudioCache(tmp_path / "cache", None), youtube)


def test_first_play_downloads_the_song_with_a_single_extraction(
    source: AudioSource, youtube: FakeYouTube
) -> None:
    audio = asyncio.run(source.get(VIDEO))

    assert youtube.extractions == 1
    assert audio == CachedAudio(VIDEO, source.cache.root / VIDEO / "audio.m4a", 165, 2, 48000)
    assert audio.path.read_bytes() == b"audio" * 100


def test_a_song_is_first_fetched_the_fast_way_without_the_ad_wait(
    source: AudioSource, youtube: FakeYouTube
) -> None:
    # The visionOS client's AAC (HLS itag 234) is served at once, remuxed to .m4a.
    asyncio.run(source.get(VIDEO))

    (options,) = youtube.options
    assert options["extractor_args"] == {"youtube": {"player_client": ["visionos"]}}
    assert options["format"] == "234"
    assert {"key": "FFmpegExtractAudio", "preferredcodec": "m4a"} in options["postprocessors"]
    assert options["concurrent_fragment_downloads"] > 1


def test_the_usual_way_is_the_fallback_when_the_fast_one_fails(
    source: AudioSource, youtube: FakeYouTube
) -> None:
    youtube.failures = 1

    audio = asyncio.run(source.get(VIDEO))

    _, usual = youtube.options
    assert "extractor_args" not in usual  # yt-dlp's default clients
    assert usual["format"].startswith("bestaudio[acodec=opus]")
    assert audio.path.name == "audio.webm"


def test_downloads_land_in_the_cache_folder_so_moving_them_stays_on_one_disk(
    source: AudioSource, youtube: FakeYouTube
) -> None:
    asyncio.run(source.get(VIDEO))

    assert Path(youtube.options[0]["outtmpl"]).is_relative_to(source.cache.root)


def test_cached_song_plays_without_youtube(source: AudioSource, youtube: FakeYouTube) -> None:
    asyncio.run(source.get(VIDEO))
    youtube.extractions = 0

    asyncio.run(source.get(VIDEO))

    assert youtube.extractions == 0


def test_two_plays_of_the_same_song_share_one_download(
    source: AudioSource, youtube: FakeYouTube
) -> None:
    async def play_twice() -> tuple[CachedAudio, CachedAudio]:
        return await asyncio.gather(source.get(VIDEO), source.get(VIDEO))

    first, second = asyncio.run(play_twice())

    assert first == second
    assert youtube.extractions == 1


def test_a_song_plays_before_the_old_ones_are_removed(
    source: AudioSource, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Reading the size of every cached song takes 0.5 to 0.8 s on the home server.
    order: list[str] = []
    played = threading.Event()

    def evict(keep: str) -> None:
        played.wait(timeout=5)
        order.append(f"evict, keep {keep}")

    monkeypatch.setattr(source.cache, "evict", evict)

    async def play() -> None:
        await source.get(VIDEO)
        order.append("play")
        played.set()
        while len(order) < 2:
            await asyncio.sleep(0.01)

    asyncio.run(play())

    assert order == ["play", f"evict, keep {VIDEO}"]


def test_prefetch_soon_only_downloads_the_last_song_asked(
    source: AudioSource, youtube: FakeYouTube, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A search typed letter by letter asks for a first result at each step.
    monkeypatch.setattr(audio, "PREFETCH_DELAY", 0.05)

    async def type_a_search() -> None:
        source.prefetch_soon(OTHER)
        source.prefetch_soon(VIDEO)
        while not source.cache.get(VIDEO):
            await asyncio.sleep(0.01)

    asyncio.run(type_a_search())

    assert youtube.extractions == 1
    assert source.cache.get(OTHER) is None


def test_songs_missing_the_fast_way_several_times_in_a_row_are_reported(
    tmp_path: Path, youtube: FakeYouTube
) -> None:
    reports: list[str] = []
    source = AudioSource(
        AudioCache(tmp_path / "cache", None), youtube, on_trouble=lambda: reports.append("trouble")
    )

    async def play(*video_ids: str) -> None:
        for video_id in video_ids:
            with contextlib.suppress(AudioUnavailable):
                await source.get(video_id)

    asyncio.run(play("xxxxxxxxxx1", "xxxxxxxxxx2", VIDEO, "xxxxxxxxxx1", "xxxxxxxxxx2"))
    assert reports == []  # VIDEO went well meanwhile

    youtube.failures = 1  # OTHER: the usual way, slower, still plays
    asyncio.run(play(OTHER))
    assert reports == ["trouble"]


def test_download_in_turn_fetches_one_song_at_a_time_and_skips_unavailable_ones(
    source: AudioSource, youtube: FakeYouTube
) -> None:
    asyncio.run(source.download_in_turn([VIDEO, "xxxxxxxxxxx", OTHER]))

    assert source.cache.get(VIDEO) is not None
    assert source.cache.get(OTHER) is not None
    assert youtube.most_running == 1


def test_download_in_turn_leaves_cached_songs_as_they_are(
    source: AudioSource, youtube: FakeYouTube
) -> None:
    # A song's last play is its metadata.json time: a prefetch must not count as one.
    asyncio.run(source.get(VIDEO))
    sidecar = source.cache.root / VIDEO / "metadata.json"
    os.utime(sidecar, (1_000_000, 1_000_000))

    asyncio.run(source.download_in_turn([VIDEO]))

    assert sidecar.stat().st_mtime == 1_000_000
    assert youtube.extractions == 1


def test_a_song_longer_than_twelve_minutes_is_not_played(
    source: AudioSource, youtube: FakeYouTube
) -> None:
    youtube.videos[VIDEO] = {**INFO, "duration": 3600}

    with pytest.raises(AudioUnavailable, match="3600"):
        asyncio.run(source.get(VIDEO))
    assert source.cache.get(VIDEO) is None


def test_a_live_stream_is_not_played(source: AudioSource, youtube: FakeYouTube) -> None:
    youtube.videos[VIDEO] = {**INFO, "duration": None, "is_live": True}

    with pytest.raises(AudioUnavailable, match="live"):
        asyncio.run(source.get(VIDEO))


def test_an_unavailable_video_is_reported(source: AudioSource) -> None:
    with pytest.raises(AudioUnavailable, match="Video unavailable"):
        asyncio.run(source.get("xxxxxxxxxxx"))


def test_cache_reads_an_entry_of_the_previous_layout(tmp_path: Path) -> None:
    entry = tmp_path / VIDEO
    entry.mkdir()
    (entry / "audio.webm").write_bytes(b"audio")
    sidecar = {"audio_file": "audio.webm", "audio_ext": "webm", "duration": 165, "asr": 48000}
    (entry / "metadata.json").write_text(json.dumps({**sidecar, "audio_channels": 2, "title": "x"}))

    audio = AudioCache(tmp_path, None).get(VIDEO)

    assert audio == CachedAudio(VIDEO, entry / "audio.webm", 165, 2, 48000)


def test_cache_removes_the_songs_played_the_longest_ago_past_its_size(tmp_path: Path) -> None:
    cache = AudioCache(tmp_path / "cache", max_bytes=1000)
    work = tmp_path / "work"
    work.mkdir()
    for number, video_id in enumerate((VIDEO, OTHER)):
        downloaded = work / f"{video_id}.webm"
        downloaded.write_bytes(b"x" * 600)
        cache.add(video_id, downloaded, INFO)
        os.utime(cache.root / video_id / "metadata.json", (number, number))  # VIDEO played first
    cache.evict(keep=OTHER)

    assert cache.get(VIDEO) is None
    assert cache.get(OTHER) is not None


def test_cache_refuses_a_video_id_that_is_not_one(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        AudioCache(tmp_path, None).get("../../etc/passwd")


def test_clear_empties_the_cache(source: AudioSource) -> None:
    asyncio.run(source.get(VIDEO))

    assert source.cache.clear() == 1
    assert source.cache.get(VIDEO) is None


def test_clear_leaves_the_folders_that_are_not_songs(tmp_path: Path) -> None:
    (tmp_path / "Orelsan").mkdir()  # cache folder set to the music folder by mistake

    assert AudioCache(tmp_path, None).clear() == 0
    assert (tmp_path / "Orelsan").is_dir()
