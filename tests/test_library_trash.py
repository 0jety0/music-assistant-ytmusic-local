"""Unit tests for the library trash."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from ytmusic_local.library_trash import (
    PLAYLISTS_DIR_NAME,
    TRASH_DIR_NAME,
    move_to_trash,
    purge_trash,
    remove_from_playlists,
)


@pytest.fixture
def library(tmp_path: Path) -> Path:
    """Library with one artist folder holding one track."""
    track = tmp_path / "music" / "Pow Wow" / "Le lion.opus"
    track.parent.mkdir(parents=True)
    track.write_bytes(b"audio")
    return tmp_path / "music"


def test_move_keeps_relative_path_and_removes_empty_folder(library: Path) -> None:
    target = move_to_trash(library, library / "Pow Wow" / "Le lion.opus")

    trashed = library / TRASH_DIR_NAME / "Pow Wow" / "Le lion.opus"
    assert target == trashed
    assert trashed.read_bytes() == b"audio"
    assert not (library / "Pow Wow").exists()
    assert library.is_dir()


def test_move_takes_the_lyrics_along(library: Path) -> None:
    (library / "Pow Wow" / "Le lion.lrc").write_text("[00:01.00]Wimoweh")

    move_to_trash(library, library / "Pow Wow" / "Le lion.opus")

    assert (library / TRASH_DIR_NAME / "Pow Wow" / "Le lion.lrc").read_text() == "[00:01.00]Wimoweh"
    assert not (library / "Pow Wow").exists()


def test_move_keeps_folder_with_other_files(library: Path) -> None:
    (library / "Pow Wow" / "Other.opus").write_bytes(b"x")

    move_to_trash(library, library / "Pow Wow" / "Le lion.opus")

    assert (library / "Pow Wow" / "Other.opus").is_file()


def test_move_replaces_older_trashed_copy(library: Path) -> None:
    old = library / TRASH_DIR_NAME / "Pow Wow" / "Le lion.opus"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"old")

    move_to_trash(library, library / "Pow Wow" / "Le lion.opus")

    assert old.read_bytes() == b"audio"


def test_move_sets_trash_date(library: Path) -> None:
    track = library / "Pow Wow" / "Le lion.opus"
    os.utime(track, (0, 0))

    target = move_to_trash(library, track)

    assert target is not None
    assert target.stat().st_mtime > time.time() - 60


@pytest.mark.parametrize(
    "relative",
    ["Pow Wow/missing.opus", "../outside.opus", f"{TRASH_DIR_NAME}/Pow Wow/x.opus"],
)
def test_move_ignores_missing_outside_or_trashed_files(library: Path, relative: str) -> None:
    (library.parent / "outside.opus").write_bytes(b"x")
    trashed = library / TRASH_DIR_NAME / "Pow Wow" / "x.opus"
    trashed.parent.mkdir(parents=True)
    trashed.write_bytes(b"x")

    assert move_to_trash(library, library / relative) is None
    assert (library.parent / "outside.opus").is_file()
    assert trashed.is_file()


def test_purge_deletes_only_old_files_and_empty_folders(library: Path) -> None:
    old = move_to_trash(library, library / "Pow Wow" / "Le lion.opus")
    recent = library / TRASH_DIR_NAME / "Other" / "recent.opus"
    recent.parent.mkdir(parents=True)
    recent.write_bytes(b"x")
    assert old is not None
    os.utime(old, (0, 0))

    assert purge_trash(library, max_age_days=30) == 1

    assert not old.parent.exists()
    assert recent.is_file()


def test_purge_without_trash(library: Path) -> None:
    assert purge_trash(library) == 0


def write_playlist(library: Path, name: str, lines: list[str]) -> Path:
    m3u = library / PLAYLISTS_DIR_NAME / name
    m3u.parent.mkdir(exist_ok=True)
    m3u.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return m3u


def test_remove_from_playlists_drops_only_that_track(library: Path) -> None:
    running = write_playlist(
        library, "Running.m3u", ["#EXTM3U", "../Other/a.opus", "../Pow Wow/Le lion.opus"]
    )
    other = write_playlist(library, "Other.m3u", ["#EXTM3U", "../Other/a.opus"])
    before = other.stat().st_mtime_ns

    changed = remove_from_playlists(library, library / "Pow Wow" / "Le lion.opus")

    assert changed == [running]
    assert running.read_text(encoding="utf-8") == "#EXTM3U\n../Other/a.opus\n"
    assert other.stat().st_mtime_ns == before


def test_remove_from_playlists_without_playlists(library: Path) -> None:
    assert remove_from_playlists(library, library / "Pow Wow" / "Le lion.opus") == []
