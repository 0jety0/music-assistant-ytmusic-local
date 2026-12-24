"""YouTube Music items as Music Assistant media items."""

from __future__ import annotations

from dataclasses import replace

from music_assistant_models.enums import AlbumType, ImageType, MediaType
from music_assistant_models.media_items import ItemMapping, MediaItemImage

from ytmusic_local.catalog import (
    AlbumRef,
    Artist,
    ArtistRef,
    Mood,
    Playlist,
    Release,
    Section,
    Song,
)
from ytmusic_local.items import Items, explore_target

ITEMS = Items(domain="ytmusic_local", instance_id="ytmusic_local--abc")
COVER = "https://yt3.googleusercontent.com/abc=w544-h544-l90-rj"
BASIQUE = Song(
    video_id="8sPJf8HTi18",
    title="Basique",
    artists=(ArtistRef("Orelsan", "UCUvTgU3Ph690heH5EVhomCg"), ArtistRef("Stromae")),
    duration=165,
    album=AlbumRef("MPREb_I9GRkxSEWV2", "La fête est finie"),
    thumbnail=COVER,
    official=True,
)


def test_track_has_its_artists_album_cover_and_youtube_music_link() -> None:
    track = ITEMS.track(BASIQUE)

    assert (track.item_id, track.name, track.duration) == ("8sPJf8HTi18", "Basique", 165)
    assert [(a.item_id, a.name) for a in track.artists] == [
        ("UCUvTgU3Ph690heH5EVhomCg", "Orelsan"),
        ("Stromae", "Stromae"),  # no channel: known by its name only
    ]
    assert isinstance(track.album, ItemMapping)
    assert (track.album.item_id, track.album.name) == ("MPREb_I9GRkxSEWV2", "La fête est finie")
    assert track.metadata.images == [
        MediaItemImage(
            type=ImageType.THUMB,
            path=COVER,
            provider="ytmusic_local--abc",
            remotely_accessible=True,
        )
    ]
    [mapping] = track.provider_mappings
    assert (mapping.item_id, mapping.provider_domain, mapping.url) == (
        "8sPJf8HTi18",
        "ytmusic_local",
        "https://music.youtube.com/watch?v=8sPJf8HTi18",
    )


def test_songs_leaves_out_videos_longer_than_twelve_minutes() -> None:
    compilation = Song("abcdefghijk", "Best of", duration=3600)

    assert [track.item_id for track in ITEMS.songs([BASIQUE, compilation])] == ["8sPJf8HTi18"]


def test_a_listed_official_song_is_remembered() -> None:
    items = Items("ytmusic_local", "ytmusic_local--abc")
    listed = items.track(BASIQUE)

    assert items.listed_track("8sPJf8HTi18") == listed
    assert items.listed_track("abcdefghijk") is None


def test_a_listed_song_whose_details_may_differ_is_not_remembered() -> None:
    # A playlist or an album gives a music video another title, artist or length than its page.
    items = Items("ytmusic_local", "ytmusic_local--abc")
    items.track(replace(BASIQUE, official=False))
    items.track(replace(BASIQUE, video_id="abcdefghijk", duration=0))

    assert items.listed_track("8sPJf8HTi18") is None
    assert items.listed_track("abcdefghijk") is None


def test_artist_keeps_its_description_and_picture() -> None:
    artist = ITEMS.artist(Artist("UCUvTgU3Ph690heH5EVhomCg", "Orelsan", COVER, "Rappeur caennais."))

    assert (artist.item_id, artist.name, artist.metadata.description) == (
        "UCUvTgU3Ph690heH5EVhomCg",
        "Orelsan",
        "Rappeur caennais.",
    )
    assert [image.path for image in artist.metadata.images or []] == [COVER]


def test_an_artist_without_a_channel_has_its_name_as_id_and_no_link() -> None:
    artist = ITEMS.artist(Artist(None, "Alban Ivanov"))

    assert (artist.item_id, artist.name) == ("Alban Ivanov", "Alban Ivanov")
    assert [mapping.url for mapping in artist.provider_mappings] == [None]


def test_album_has_its_release_type_year_and_artists() -> None:
    single = AlbumRef(
        "MPREb_single",
        "Ça fait mal",
        (ArtistRef("Orelsan", "UCUvTgU3Ph690heH5EVhomCg"),),
        2026,
        Release.SINGLE,
    )

    album = ITEMS.album(single)

    assert (album.item_id, album.name, album.year, album.album_type) == (
        "MPREb_single",
        "Ça fait mal",
        2026,
        AlbumType.SINGLE,
    )
    assert [(a.media_type, a.item_id) for a in album.artists] == [
        (MediaType.ARTIST, "UCUvTgU3Ph690heH5EVhomCg")
    ]


def test_playlist_is_read_only_and_owned_by_its_author() -> None:
    playlist = ITEMS.playlist(Playlist("PLdisney", "Disney Francais", owner="Jim Music"))

    assert (playlist.item_id, playlist.owner, playlist.is_editable) == (
        "PLdisney",
        "Jim Music",
        False,
    )


def test_folder_is_a_browse_path_of_this_provider_instance() -> None:
    folder = ITEMS.folder("mood/ggMPOg1", "Sommeil")

    assert (folder.item_id, folder.name, folder.provider) == (
        "mood/ggMPOg1",
        "Sommeil",
        "ytmusic_local--abc",
    )
    assert folder.path == "ytmusic_local--abc://mood/ggMPOg1"


def test_a_mood_folder_opens_its_playlists_and_its_parent_lists_the_moods_of_its_section() -> None:
    # Music Assistant's ".." and breadcrumb open the parent path: it must be a real listing.
    mood = ITEMS.mood_folder(1, Mood("Rap français", "ggMP/3=="))
    parent = mood.path.rsplit("/", 1)[0]

    assert mood.name == "Rap français"
    assert explore_target(mood.path) == (1, "ggMP/3==")
    assert explore_target(parent) == (1, None)
    assert ITEMS.section_folder(1, Section("Genres", ())).path == parent
    assert explore_target(parent.rsplit("/", 1)[0]) == (None, None)
