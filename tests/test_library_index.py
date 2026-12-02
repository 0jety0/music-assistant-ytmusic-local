"""Tests for library_index: find an exported video wherever the file was moved."""

from __future__ import annotations

import os
from pathlib import Path

from ytmusic_local.library_index import (
    LibraryIndex,
    audio_files,
    video_id_from_url,
)


def write_song(path: Path, video_id: str) -> Path:
    """A fake audio file: its content stands for the video ID tag."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(video_id, encoding="utf-8")
    return path


class CountingReader:
    """Reads the fake tag and counts the files read."""

    def __init__(self) -> None:
        self.read: list[Path] = []

    def __call__(self, path: Path) -> str | None:
        self.read.append(path)
        return path.read_text(encoding="utf-8") or None


def test_video_id_from_url() -> None:
    assert video_id_from_url("https://www.youtube.com/watch?v=mviANy7XGEw") == "mviANy7XGEw"
    assert video_id_from_url("https://www.youtube.com/watch?list=x&v=abc") == "abc"
    assert video_id_from_url("not a url") is None


def test_audio_files_skips_hidden_folders_and_other_files(tmp_path: Path) -> None:
    song = write_song(tmp_path / "Fredz" / "Le stade.opus", "a")
    write_song(tmp_path / ".trash" / "Fredz" / "Old.opus", "b")
    write_song(tmp_path / "Fredz" / "Le stade.lrc", "")

    assert audio_files(tmp_path) == [song]


def test_find_returns_the_file_of_the_video(tmp_path: Path) -> None:
    song = write_song(tmp_path / "Fredz" / "Le stade.opus", "mviANy7XGEw")
    index = LibraryIndex(tmp_path, CountingReader())

    assert index.find("mviANy7XGEw") == song
    assert index.find("unknown") is None


def test_find_follows_a_moved_file(tmp_path: Path) -> None:
    old = write_song(tmp_path / "Fredz" / "Le stade.opus", "mviANy7XGEw")
    index = LibraryIndex(tmp_path, CountingReader())
    index.find("mviANy7XGEw")

    new = tmp_path / "Fredz" / "Le stade" / "Le stade.opus"
    new.parent.mkdir()
    old.rename(new)

    assert index.find("mviANy7XGEw") == new


def test_find_reads_only_new_or_changed_files(tmp_path: Path) -> None:
    first = write_song(tmp_path / "A" / "One.opus", "one")
    reader = CountingReader()
    index = LibraryIndex(tmp_path, reader)
    index.find("one")

    second = write_song(tmp_path / "B" / "Two.opus", "two")
    write_song(first, "retagged")
    os.utime(first, (1, 1))  # a changed mtime, whatever the clock resolution
    reader.read.clear()

    assert index.find("two") == second
    assert sorted(reader.read) == [first, second]
    assert index.find("one") is None
