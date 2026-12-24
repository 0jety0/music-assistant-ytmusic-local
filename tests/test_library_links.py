"""Artists and albums of the library found on YouTube Music by the songs they hold."""

from __future__ import annotations

from fakes import FakeYTMusic

from ytmusic_local.catalog import OFFICIAL, Artist, Catalog, Json
from ytmusic_local.library_links import LocalSong, find_album, find_artist

RADIOACTIVE = LocalSong("Imagine Dragons", "Radioactive", 187)
DEMONS = LocalSong("Imagine Dragons", "Demons", 176)


def song(title: str, seconds: int, artist: str = "Imagine Dragons", channel: str = "UC1") -> Json:
    return {
        "videoId": title,
        "videoType": OFFICIAL,
        "title": title,
        "duration_seconds": seconds,
        "artists": [{"name": artist, "id": channel}],
    }


def catalog_with_album(title: str, tracks: list[Json]) -> Catalog:
    result = {"browseId": "MPREb_1", "title": title}
    return Catalog(
        FakeYTMusic(searches={"albums": [result]}, albums={"MPREb_1": {"tracks": tracks}})
    )


def album_id(catalog: Catalog, songs: list[LocalSong]) -> str | None:
    album = find_album(catalog, "Imagine Dragons", "Night Visions", songs)
    return album.browse_id if album else None


def test_an_album_is_found_in_another_edition_when_it_holds_the_local_songs() -> None:
    tracks = [song("Radioactive", 188), song("Tiptoe", 194), song("Demons", 176)]
    catalog = catalog_with_album("Night Visions (Expanded Edition)", tracks)

    assert album_id(catalog, [RADIOACTIVE, DEMONS]) == "MPREb_1"


def test_an_album_without_one_of_the_local_songs_is_another_album() -> None:
    catalog = catalog_with_album("Night Visions", [song("Radioactive", 187)])

    assert album_id(catalog, [RADIOACTIVE, DEMONS]) is None


def test_an_album_with_other_recordings_is_another_album() -> None:
    live = catalog_with_album("Night Visions (Live)", [song("Radioactive", 260)])
    cover = catalog_with_album("Night Visions", [song("Radioactive", 187, "Baby Rockstar")])

    assert album_id(live, [RADIOACTIVE]) is None
    assert album_id(cover, [RADIOACTIVE]) is None


def test_an_album_with_another_title_or_no_local_song_is_not_searched_further() -> None:
    catalog = catalog_with_album("Best of", [song("Radioactive", 187)])

    assert album_id(catalog, [RADIOACTIVE]) is None
    assert album_id(catalog, []) is None


def test_an_artist_is_the_one_credited_on_a_local_song() -> None:
    tryo = song("L'hymne de nos campagnes", 240, "Tryo", "UC_the_band")
    catalog = Catalog(
        FakeYTMusic(searches={"songs": [song("Tryo", 100, "Tryo", "UC_other"), tryo]})
    )
    local = LocalSong("Tryo", "L’hymne de nos campagnes", 241)

    assert find_artist(catalog, "Tryo", [local]) == Artist("UC_the_band", "Tryo")
    assert find_artist(catalog, "Tryo", [local._replace(duration=300)]) is None
