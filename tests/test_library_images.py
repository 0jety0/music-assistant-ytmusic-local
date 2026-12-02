"""Unit tests for the library images cleanup."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ytmusic_local.library_images import without_missing_images

LOCAL = "filesystem_local--abc"


@dataclass(frozen=True)
class Image:
    """The fields of Music Assistant's MediaItemImage the cleanup reads."""

    path: str
    provider: str = LOCAL
    remotely_accessible: bool = False


def image(path: str, provider: str = LOCAL, remote: bool = False) -> Image:
    return Image(path, provider, remote)


def test_drops_local_images_whose_file_is_gone_and_keeps_the_order(tmp_path: Path) -> None:
    (tmp_path / "Orelsan" / "La fête est finie").mkdir(parents=True)
    (tmp_path / "Orelsan" / "La fête est finie" / "Basique.opus").write_bytes(b"x")
    old, new = image("Orelsan/Basique.opus"), image("Orelsan/La fête est finie/Basique.opus")
    remote = image("https://fanart.tv/a.jpg", provider="fanarttv", remote=True)

    kept = without_missing_images([old, remote, new], {LOCAL: tmp_path})

    assert kept == [remote, new]


def test_keeps_images_of_other_providers(tmp_path: Path) -> None:
    other = image("Some/missing.opus", provider="filesystem_local--other")

    assert without_missing_images([other], {LOCAL: tmp_path}) == [other]
