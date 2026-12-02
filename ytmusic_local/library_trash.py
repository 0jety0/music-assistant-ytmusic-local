"""Move library files to a trash folder instead of deleting them.

"Remove from library" in Music Assistant only drops the database record: the file
stays on disk and the next scan adds the track back. The provider calls
move_to_trash() for the removed track's file, so the removal sticks and can be
undone by moving the file back.

The trash is ``<library>/.trash/<same relative path>``. Music Assistant skips
folders starting with "." when scanning, and the trash sits on the same disk as
the library, so a move is a rename. The lyrics file (.lrc) goes along with the
track, and remove_from_playlists() drops the track from the .m3u playlists (restoring
a track means adding it back to its playlists by hand). Files are purged after
TRASH_MAX_AGE_DAYS. Blocking code: call it through asyncio.to_thread().
"""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

TRASH_DIR_NAME = ".trash"
TRASH_MAX_AGE_DAYS = 30
PLAYLISTS_DIR_NAME = "Playlists"
SIDECAR_SUFFIXES = (".lrc",)  # files named like the track that go along with it


def trash_dir(library_dir: Path) -> Path:
    """Return the trash folder of a library."""
    return library_dir / TRASH_DIR_NAME


def move_to_trash(library_dir: Path, file_path: Path) -> Path | None:
    """Move a library file to the trash, keeping its relative path.

    Returns the new path, or None when the file is missing or outside the library
    (never touch anything else). Empty folders left behind are removed.
    """
    library_dir = library_dir.resolve()
    trash = trash_dir(library_dir)
    file_path = file_path.resolve()
    if not file_path.is_file() or not file_path.is_relative_to(library_dir):
        return None
    if file_path.is_relative_to(trash):
        return None
    target = trash / file_path.relative_to(library_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    for suffix in SIDECAR_SUFFIXES:
        sidecar = file_path.with_suffix(suffix)
        if sidecar.is_file():
            _move(sidecar, target.with_suffix(suffix))
    _move(file_path, target)
    _remove_empty_parents(file_path.parent, stop=library_dir)
    return target


def remove_from_playlists(library_dir: Path, file_path: Path) -> list[Path]:
    """Drop the lines pointing to file_path from the library's .m3u playlists.

    Returns the playlists that changed; the others are not rewritten.
    """
    file_path = file_path.resolve()
    changed = []
    for m3u in sorted((library_dir / PLAYLISTS_DIR_NAME).glob("*.m3u")):
        lines = m3u.read_text(encoding="utf-8").splitlines()
        kept = [
            line
            for line in lines
            if not line or line.startswith("#") or (m3u.parent / line).resolve() != file_path
        ]
        if kept != lines:
            m3u.write_text("\n".join(kept) + "\n", encoding="utf-8")
            changed.append(m3u)
    return changed


def purge_trash(library_dir: Path, max_age_days: int = TRASH_MAX_AGE_DAYS) -> int:
    """Delete trashed files older than max_age_days; return how many were deleted."""
    trash = trash_dir(library_dir)
    if not trash.is_dir():
        return 0
    limit = time.time() - max_age_days * 86400
    deleted = 0
    for path in sorted(trash.rglob("*"), reverse=True):  # children before their folder
        if path.is_file() and path.stat().st_mtime < limit:
            path.unlink()
            deleted += 1
        elif path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    return deleted


def _move(source: Path, target: Path) -> None:
    """Move a file, replacing an older trashed copy; mtime = trash date (see purge_trash)."""
    shutil.move(source, target)
    os.utime(target)


def _remove_empty_parents(folder: Path, stop: Path) -> None:
    """Remove folder and its parents while they are empty, never stop itself."""
    while folder != stop and folder.is_relative_to(stop) and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent
