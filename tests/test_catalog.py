"""YouTube Music catalog: what the provider reads from ytmusicapi's JSON."""

from __future__ import annotations

import pytest
from fakes import FakeYTMusic

from ytmusic_local.catalog import (
    OFFICIAL,
    AlbumRef,
    Artist,
    ArtistRef,
    Catalog,
    Charts,
    Explore,
    Json,
    Mood,
    NotFound,
    Playlist,
    Release,
    Section,
    Song,
)

ORELSAN = {"name": "Orelsan", "id": "UCUvTgU3Ph690heH5EVhomCg"}
THUMBS = [
    {"url": "https://yt3.googleusercontent.com/abc=w60-h60-l90-rj", "width": 60, "height": 60},
    {"url": "https://yt3.googleusercontent.com/abc=w120-h120-l90-rj", "width": 120, "height": 120},
]
COVER = "https://yt3.googleusercontent.com/abc=w544-h544-l90-rj"
BASIQUE: Json = {
    "title": "Basique",
    "album": {"name": "La fête est finie", "id": "MPREb_I9GRkxSEWV2"},
    "videoId": "8sPJf8HTi18",
    "videoType": OFFICIAL,
    "duration": "2:45",
    "duration_seconds": 165,
    "artists": [ORELSAN],
    "thumbnails": THUMBS,
}
CLIP: Json = {**BASIQUE, "videoId": "2bjk26RwjyU", "videoType": "MUSIC_VIDEO_TYPE_OMV"}
BASIQUE_SONG = Song(
    video_id="8sPJf8HTi18",
    title="Basique",
    artists=(ArtistRef("Orelsan", "UCUvTgU3Ph690heH5EVhomCg"),),
    duration=165,
    album=AlbumRef("MPREb_I9GRkxSEWV2", "La fête est finie"),
    thumbnail=COVER,
    official=True,
)


def test_search_songs_keeps_official_songs_with_artist_album_duration_and_a_large_cover() -> None:
    catalog = Catalog(FakeYTMusic(searches={"songs": [CLIP, BASIQUE]}))

    assert catalog.search_songs("orelsan basique", 5) == [BASIQUE_SONG]


def test_song_reads_the_video_with_its_year() -> None:
    seed = {**BASIQUE, "thumbnail": THUMBS, "thumbnails": None, "year": "2017", "length": "2:45"}
    catalog = Catalog(FakeYTMusic(watch={"8sPJf8HTi18": [seed]}))

    song = catalog.song("8sPJf8HTi18")

    assert song.year == 2017
    assert song.duration == 165
    assert song.thumbnail == COVER


def test_song_unknown_to_youtube_music_is_not_found() -> None:
    catalog = Catalog(FakeYTMusic())

    with pytest.raises(NotFound):
        catalog.song("xxxxxxxxxxx")


def artist_page(**sections: Json) -> Json:
    return {
        "name": "Orelsan",
        "description": "Rappeur caennais.",
        "thumbnails": THUMBS,
        "songs": {"browseId": "VLOLAK5uy_songs", "results": []},
        **sections,
    }


def release(title: str, year: str = "2026", kind: str = "Album") -> Json:
    return {"title": title, "browseId": f"MPREb_{title}", "year": year, "type": kind}


def test_artist_is_read_with_a_single_request() -> None:
    # Music Assistant reads the artists of a song before playing it. The fake has neither the
    # songs playlist (4 MB) nor the full list of releases: reading them would fail.
    page = artist_page(
        albums={"results": [release("Civilisation")], "browseId": "x", "params": "y"}
    )

    artist = Catalog(FakeYTMusic(artists={ORELSAN["id"]: page})).artist(ORELSAN["id"])

    assert (artist.name, artist.description, artist.thumbnail) == (
        "Orelsan",
        "Rappeur caennais.",
        COVER,
    )


def test_artist_songs_are_the_official_ones_of_its_songs_playlist() -> None:
    client = FakeYTMusic(
        artists={ORELSAN["id"]: artist_page()},
        playlists={"OLAK5uy_songs": {"title": "Songs", "tracks": [CLIP] + [BASIQUE] * 100}},
    )
    catalog = Catalog(client)

    assert catalog.artist_songs(catalog.artist(ORELSAN["id"])) == [BASIQUE_SONG] * 100


def test_artist_releases_are_all_its_albums_then_all_its_singles() -> None:
    # The page lists 10 releases of each kind at most, and links the full list past that.
    page = artist_page(
        albums={"results": [release("new")], "browseId": "MPAD", "params": "all albums"},
        singles={"results": [release("single", kind="Single")], "browseId": None},
    )
    client = FakeYTMusic(
        artists={ORELSAN["id"]: page},
        releases={"all albums": [release("new"), release("old", "2009")]},
    )
    catalog = Catalog(client)

    releases = catalog.artist_releases(catalog.artist(ORELSAN["id"]))

    artists = (ArtistRef("Orelsan", ORELSAN["id"]),)
    assert releases == [
        AlbumRef("MPREb_new", "new", artists, 2026),
        AlbumRef("MPREb_old", "old", artists, 2009),
        AlbumRef("MPREb_single", "single", artists, 2026, Release.SINGLE),
    ]


def test_artist_releases_are_those_of_the_page_when_the_full_list_fails() -> None:
    page = artist_page(albums={"results": [release("new")], "browseId": "x", "params": "unknown"})
    catalog = Catalog(FakeYTMusic(artists={ORELSAN["id"]: page}))

    releases = catalog.artist_releases(catalog.artist(ORELSAN["id"]))

    assert [album.title for album in releases] == ["new"]


def test_a_plain_channel_without_an_artist_page_is_known_by_its_name() -> None:
    client = FakeYTMusic(users={"UC8I-UIlXPNS4luC4iV7dRdQ": {"name": "Titounis"}})
    catalog = Catalog(client)

    artist = catalog.artist("UC8I-UIlXPNS4luC4iV7dRdQ")

    assert (artist.channel_id, artist.name) == ("UC8I-UIlXPNS4luC4iV7dRdQ", "Titounis")
    assert catalog.artist_songs(artist) == []
    assert catalog.artist_releases(artist) == []


def test_an_artist_not_read_because_of_the_network_is_not_taken_for_a_plain_channel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Music Assistant keeps the answer for days: it would hide the artist's page and albums.
    client = FakeYTMusic(users={"UCUvTgU3Ph690heH5EVhomCg": {"name": "Orelsan"}})

    def offline(channel_id: str) -> Json:
        raise ConnectionError

    monkeypatch.setattr(client, "get_artist", offline)

    with pytest.raises(NotFound):
        Catalog(client).artist("UCUvTgU3Ph690heH5EVhomCg")


def test_an_artist_credited_without_a_channel_is_known_by_its_name_alone() -> None:
    # items.py gives such a guest its name as ID: it has no page on YouTube Music.
    catalog = Catalog(FakeYTMusic())

    assert catalog.artist("Alban Ivanov") == Artist(None, "Alban Ivanov")
    assert catalog.artist_songs(Artist(None, "Alban Ivanov")) == []


def test_album_has_the_official_recordings_in_place_of_the_music_videos() -> None:
    # YouTube Music's album page links the videos of some songs, its audio playlist never does.
    official = {**BASIQUE, "title": "Basique (audio)"}
    other = {**BASIQUE, "videoId": "abcdefghijk"}
    client = FakeYTMusic(
        albums={"MPREb_album": {"audioPlaylistId": "OLAK5uy_album", "tracks": [CLIP, other]}},
        playlists={"OLAK5uy_album": {"tracks": [official, other]}},
    )

    tracks = Catalog(client).album("MPREb_album").tracks

    assert [(song.video_id, song.title, song.official) for song in tracks] == [
        ("8sPJf8HTi18", "Basique", True),
        ("abcdefghijk", "Basique", True),
    ]


@pytest.mark.parametrize(
    "playlist",
    [
        pytest.param([BASIQUE, BASIQUE], id="another number of songs"),
        pytest.param([{**BASIQUE, "duration_seconds": 300}], id="another length"),
        pytest.param([CLIP], id="not official either"),
        pytest.param(None, id="playlist not found"),
    ],
)
def test_album_keeps_a_music_video_without_a_sure_official_recording(
    playlist: list[Json] | None,
) -> None:
    client = FakeYTMusic(
        albums={"MPREb_album": {"audioPlaylistId": "OLAK5uy_album", "tracks": [CLIP]}},
        playlists={"OLAK5uy_album": {"tracks": playlist}} if playlist else {},
    )

    [song] = Catalog(client).album("MPREb_album").tracks

    assert song.video_id == CLIP["videoId"]


def test_new_releases_are_the_latest_album_and_single_of_each_artist() -> None:
    page = artist_page(
        albums={"results": [release("new album"), release("older")]},
        singles={"results": [release("old single", "2024")]},
    )
    client = FakeYTMusic(
        searches={"artists": [{"artist": "OrelSan", "browseId": ORELSAN["id"]}]},
        artists={ORELSAN["id"]: page},
    )

    releases = Catalog(client).new_releases(["Orelsan", "Someone else"], since=2026)

    # "Someone else": the search answers with another artist, whose releases are not wanted
    assert [(album.title, album.artists) for album in releases] == [
        ("new album", (ArtistRef("Orelsan", ORELSAN["id"]),))
    ]


def test_album_tracks_carry_the_album_cover_and_reference() -> None:
    track = {**CLIP, "album": "La fuite en avant", "thumbnails": None, "duration": "4:29"}
    client = FakeYTMusic(
        albums={
            "MPREb_album": {
                "title": "La fuite en avant",
                "type": "Album",
                "year": "2025",
                "artists": [ORELSAN],
                "thumbnails": THUMBS,
                "tracks": [track],
            }
        }
    )

    album = Catalog(client).album("MPREb_album")

    ref = AlbumRef(
        "MPREb_album",
        "La fuite en avant",
        artists=(ArtistRef("Orelsan", ORELSAN["id"]),),
        year=2025,
        thumbnail=COVER,
    )
    assert album.ref == ref
    assert [(t.video_id, t.album, t.thumbnail, t.official) for t in album.tracks] == [
        ("2bjk26RwjyU", ref, COVER, False)
    ]


def test_playlist_keeps_every_track_with_its_owner() -> None:
    client = FakeYTMusic(
        playlists={
            "PLdisney": {
                "title": "Disney Francais",
                "author": {"name": "Jim Music", "id": "UCjim"},
                "thumbnails": THUMBS,
                "tracks": [CLIP, BASIQUE],
            }
        }
    )

    playlist = Catalog(client).playlist("PLdisney", 100)

    assert (playlist.title, playlist.owner, playlist.thumbnail) == (
        "Disney Francais",
        "Jim Music",
        COVER,
    )
    assert [t.video_id for t in playlist.tracks] == ["2bjk26RwjyU", "8sPJf8HTi18"]


def test_playlist_keeps_at_most_the_songs_asked_for() -> None:
    tracks = [{**BASIQUE, "videoId": f"song{number:07}"} for number in range(5)]
    catalog = Catalog(FakeYTMusic(playlists={"PLlong": {"title": "Long", "tracks": tracks}}))

    assert len(catalog.playlist("PLlong", 3).tracks) == 3


def test_radio_keeps_official_songs() -> None:
    other = {**BASIQUE, "videoId": "otherSong01"}
    catalog = Catalog(FakeYTMusic(radios={"8sPJf8HTi18": [BASIQUE, CLIP, other]}))

    assert [s.video_id for s in catalog.radio("8sPJf8HTi18", 25)] == ["8sPJf8HTi18", "otherSong01"]


def test_radio_from_a_music_video_restarts_from_its_official_song() -> None:
    other = {**BASIQUE, "videoId": "otherSong01"}
    client = FakeYTMusic(
        searches={"songs": [BASIQUE]},
        radios={
            "2bjk26RwjyU": [CLIP, {**CLIP, "videoId": "otherClip01"}],
            "8sPJf8HTi18": [BASIQUE, other],
        },
    )

    assert [s.video_id for s in Catalog(client).radio("2bjk26RwjyU", 25)] == [
        "8sPJf8HTi18",
        "otherSong01",
    ]


def test_a_failed_search_is_reported_as_not_found() -> None:
    class Offline(FakeYTMusic):
        def search(self, query: str, *, filter: str, limit: int) -> list[Json]:
            raise ConnectionError("Network is unreachable")

    with pytest.raises(NotFound):
        Catalog(Offline()).official_song_id("Orelsan", "Basique")


def test_official_song_id_is_the_first_official_search_result() -> None:
    catalog = Catalog(FakeYTMusic(searches={"songs": [CLIP, BASIQUE]}))

    assert catalog.official_song_id("Orelsan", "Basique") == "8sPJf8HTi18"
    assert Catalog(FakeYTMusic()).official_song_id("Orelsan", "Inconnue") is None


def test_search_artists_albums_and_playlists() -> None:
    client = FakeYTMusic(
        searches={
            "artists": [{"artist": "Orelsan", "browseId": ORELSAN["id"], "thumbnails": THUMBS}],
            "albums": [
                {
                    "title": "La fuite en avant",
                    "type": "Album",
                    "year": "2025",
                    "artists": [ORELSAN],
                    "browseId": "MPREb_album",
                    "thumbnails": THUMBS,
                }
            ],
            "playlists": [
                {
                    "title": "Disney Francais",
                    "author": "Jim Music",
                    "browseId": "VLPLdisney",
                    "thumbnails": THUMBS,
                }
            ],
        }
    )
    catalog = Catalog(client)

    assert [(a.channel_id, a.name, a.thumbnail) for a in catalog.search_artists("orelsan", 5)] == [
        (ORELSAN["id"], "Orelsan", COVER)
    ]
    assert [(a.browse_id, a.year, a.artists) for a in catalog.search_albums("orelsan", 5)] == [
        ("MPREb_album", 2025, (ArtistRef("Orelsan", ORELSAN["id"]),))
    ]
    assert [(p.playlist_id, p.owner) for p in catalog.search_playlists("disney", 5)] == [
        ("PLdisney", "Jim Music")
    ]


def test_explore_lists_the_moods_and_genres_by_section() -> None:
    moods = {
        "Humeurs et moments": [{"title": "Sommeil", "params": "ggMPOg1"}],
        "Genres": [{"title": "Rap français", "params": "ggMPOg2"}],
    }
    explore = Explore(FakeYTMusic(moods=moods))

    assert explore.sections() == [
        Section("Humeurs et moments", (Mood("Sommeil", "ggMPOg1"),)),
        Section("Genres", (Mood("Rap français", "ggMPOg2"),)),
    ]


def test_explore_out_of_reach_is_not_found() -> None:
    with pytest.raises(NotFound):
        Explore(FakeYTMusic()).sections()


def test_mood_playlists_have_their_title_description_and_a_large_cover() -> None:
    playlist = {
        "title": "Berceuses",
        "playlistId": "RDCLAK5uy_abc",
        "thumbnails": THUMBS,
        "description": "Pour s'endormir",
    }
    explore = Explore(FakeYTMusic(mood_playlists={"ggMPOg1": [playlist]}))

    assert explore.mood_playlists("ggMPOg1") == [
        Playlist("RDCLAK5uy_abc", "Berceuses", thumbnail=COVER, description="Pour s'endormir")
    ]


def test_a_mood_youtube_music_fails_to_read_is_not_found() -> None:
    with pytest.raises(NotFound):
        Explore(FakeYTMusic()).mood_playlists("ggMPOg3")


def test_charts_have_the_top_video_playlists_and_artists_of_the_country() -> None:
    charts = {
        "videos": [
            {"title": "Top 100 France", "playlistId": "PL4fGSI1pDJn5", "thumbnails": THUMBS}
        ],
        "artists": [
            {"title": "Ninho", "browseId": "UCoxsSrsAg3_DqsRsc1OvhBQ", "thumbnails": THUMBS}
        ],
    }
    explore = Explore(FakeYTMusic(charts=charts))

    assert explore.charts() == Charts(
        playlists=(Playlist("PL4fGSI1pDJn5", "Top 100 France", thumbnail=COVER),),
        artists=(Artist("UCoxsSrsAg3_DqsRsc1OvhBQ", "Ninho", COVER),),
    )
