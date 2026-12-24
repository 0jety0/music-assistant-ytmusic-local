"""Unit tests for the discoveries ranking."""

from __future__ import annotations

from ytmusic_local.catalog import ArtistRef, Song
from ytmusic_local.discover import (
    MAX_PER_ARTIST,
    KidsMusic,
    Library,
    normalize,
    pick_seeds,
    rank,
    rank_kids,
    same_song,
    song_key,
    with_heard,
)


def song(video_id: str, artist: str, title: str) -> Song:
    return Song(video_id, title, artists=(ArtistRef(artist),), official=True)


EMPTY = Library(video_ids=set(), song_keys=set(), artists=set())


def test_normalize_drops_case_accents_brackets_and_featuring() -> None:
    assert normalize('J’ai un Rêve (De "Raiponce") [Live]') == "j ai un reve"
    assert normalize("Basique feat. Stromae") == "basique"
    assert normalize("  AC/DC ") == "ac dc"


def test_song_key_matches_the_same_song_written_differently() -> None:
    assert song_key("Nino Ferrer", "Le Sud") == song_key("nino ferrer", "Le sud (Remastered)")


def test_pick_seeds_keeps_the_newest_track_of_each_artist() -> None:
    plays = [
        ("Tryo", "Serre-moi"),
        ("Nino Ferrer", "Le Sud"),
        ("tryo", "Ce que l'on s'aime"),
        ("", "x"),
    ]

    assert pick_seeds(plays, count=5) == [("Tryo", "Serre-moi"), ("Nino Ferrer", "Le Sud")]
    assert pick_seeds(plays, count=1) == [("Tryo", "Serre-moi")]


KIDS = KidsMusic(["Andreea's Music Box", "comptines", " "])


def test_kids_music_is_known_by_the_words_of_its_artist_or_title() -> None:
    assert KIDS.has("andreea’s music box", "Meunier, tu dors")
    assert KIDS.has("Les Amis", "Les plus belles comptines de Noël")
    assert not KIDS.has("Julien Doré", "Coco Câline")
    assert not KidsMusic([]).has("Andreea's Music Box", "Comptines")


def test_kids_music_is_split_from_the_plays() -> None:
    adult, kids = ("Julien Doré", "Le lac"), ("Andreea's Music Box", "Lundi matin")

    assert KIDS.split([kids, adult]) == ([adult], [kids])


def test_rank_kids_keeps_a_song_of_a_new_artist_from_a_single_seed() -> None:
    known, unknown = song("a", "Titounis", "Une souris verte"), song("b", "X", "Pomme de reinette")
    library = Library(video_ids={"a"}, song_keys=set(), artists=set())

    assert rank_kids([[known, unknown]], library) == [unknown]


def test_rank_puts_songs_suggested_by_more_seeds_first() -> None:
    library = Library(video_ids=set(), song_keys=set(), artists={"manu chao", "danakil"})
    a, b = song("a", "Manu Chao", "Bongo Bong"), song("b", "Danakil", "Marley")

    known, new = rank([[a, b], [b]], library)

    assert known == [b, a]
    assert new == []


def test_rank_keeps_new_artists_suggested_by_at_least_two_seeds() -> None:
    once, twice = song("a", "Robert Rozmus", "Plac Cudów"), song("b", "Ridan", "Ulysse")

    _, new = rank([[once, twice], [twice]], EMPTY)

    assert new == [twice]


def test_rank_leaves_out_library_songs_by_id_or_by_name() -> None:
    library = Library(video_ids={"a"}, song_keys={song_key("Tryo", "Serre-moi")}, artists=set())
    radio = [
        song("a", "X", "Y"),
        song("b", "TRYO", "Serre-moi (Live)"),
        song("c", "Ridan", "Ulysse"),
    ]

    known, new = rank([radio, radio], library)

    assert [s.video_id for s in known + new] == ["c"]


def test_rank_splits_known_and_new_artists() -> None:
    library = Library(video_ids=set(), song_keys=set(), artists={normalize("Tryo")})
    tryo, ridan = song("a", "Tryo", "J'ai rien prévu"), song("b", "Ridan", "Ulysse")

    known, new = rank([[tryo, ridan], [ridan]], library)

    assert known == [tryo]
    assert new == [ridan]


def test_rank_shows_a_song_once_across_rows_in_its_best_ranked_version() -> None:
    library = Library(video_ids=set(), song_keys=set(), artists={normalize("Emmanuel Curtil")})
    known_version = song("a", "Emmanuel Curtil", "L'amour brille sous les étoiles")
    new_version = song("b", "Anne Sila", 'L\'amour brille sous les étoiles (De "Le Roi Lion")')

    known, new = rank([[known_version, new_version], [new_version], [new_version]], library)

    assert known == []
    assert new == [new_version]


def test_rank_counts_a_seed_once_when_its_radio_repeats_a_song() -> None:
    album, remaster = song("a", "Ridan", "Ulysse"), song("b", "Ridan", "Ulysse (Remastered 2011)")

    _, new = rank([[album, remaster]], EMPTY)

    assert new == []


def test_rank_tells_apart_titles_written_in_other_scripts() -> None:
    library = Library(video_ids=set(), song_keys=set(), artists={normalize("Кино")})
    blood, cuckoo = song("a", "Кино", "Группа крови"), song("b", "Кино", "Кукушка")

    known, _ = rank([[blood, cuckoo]], library)

    assert known == [blood, cuckoo]


def test_songs_heard_lately_are_not_discovered_and_their_artists_are_known() -> None:
    heard = song("a", "Manu Chao", "Bongo Bong")
    other = song("b", "Manu Chao", "Clandestino")

    known, new = rank([[heard, other]], with_heard(EMPTY, [("Manu Chao", "Bongo Bong")]))

    assert known == [other]
    assert new == []


def test_rank_limits_songs_per_artist_and_duplicates() -> None:
    radio = [song(str(i), "Tryo", f"Titre {i}") for i in range(5)]
    duplicate = song("dup", "Tryo", "Titre 0")

    _, new = rank([radio + [duplicate], radio], EMPTY)

    assert [s.video_id for s in new] == [str(i) for i in range(MAX_PER_ARTIST)]


def test_same_song_needs_same_artist_title_and_length() -> None:
    basique = ("Orelsan", "Basique", 164.0)

    assert same_song(*basique, "ORELSAN", "Basique (Clip officiel)", 165.5)
    assert not same_song(*basique, "Orelsan", "Basique", 190.0)  # another version
    assert not same_song(*basique, "Orelsan", "San", 164.0)
