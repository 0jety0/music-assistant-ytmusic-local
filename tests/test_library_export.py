"""Library export: where a song goes and how it is tagged."""

from __future__ import annotations

from pathlib import Path

from ytmusic_local.audio import CachedAudio
from ytmusic_local.catalog import AlbumRef, ArtistRef, Song
from ytmusic_local.library_export import export_to_library, library_tags
from ytmusic_local.lyrics import Lyrics

BASIQUE = Song(
    video_id="8sPJf8HTi18",
    title="Basique",
    artists=(ArtistRef("Orelsan", "UCUvTgU3Ph690heH5EVhomCg"), ArtistRef("Stromae")),
    duration=165,
    album=AlbumRef("MPREb_I9GRkxSEWV2", "La fête est finie"),
    year=2017,
)


def test_tags_come_from_youtube_music_with_the_album_artist_and_plain_lyrics() -> None:
    tags = library_tags(BASIQUE, ["Orelsan", "Stromae"], Lyrics(synced=None, plain="Simple"))

    assert tags == {
        "artist": ["Orelsan", "Stromae"],
        "title": "Basique",
        "album": "La fête est finie",
        "albumartist": "Orelsan",
        "date": "2017",
        "url": "https://www.youtube.com/watch?v=8sPJf8HTi18",
        "lyrics": "Simple",
    }


def test_synced_lyrics_stay_out_of_the_tags_and_no_album_means_no_album_artist() -> None:
    single = Song("abcdefghijk", "Basique", artists=(ArtistRef("Orelsan"),))

    tags = library_tags(single, ["Orelsan"], Lyrics(synced="[00:01.00] Simple", plain="Simple"))

    assert (tags["album"], tags["albumartist"], tags["date"], tags["lyrics"]) == (
        None,
        None,
        None,
        None,
    )


def test_a_song_shorter_than_a_minute_is_not_copied(tmp_path: Path) -> None:
    audio = CachedAudio(BASIQUE.video_id, tmp_path / "audio.webm", duration=42)

    assert export_to_library(tmp_path / "music", BASIQUE, audio) is None
    assert not (tmp_path / "music").exists()


def test_a_song_already_at_its_place_is_kept(tmp_path: Path) -> None:
    library = tmp_path / "music"
    existing = library / "Orelsan" / "Basique.opus"
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"already there")
    audio = CachedAudio(BASIQUE.video_id, tmp_path / "audio.webm", duration=165)

    assert export_to_library(library, BASIQUE, audio) == existing
    assert existing.read_bytes() == b"already there"
