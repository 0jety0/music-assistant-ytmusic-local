"""Unit tests for the LRCLIB lyrics lookup."""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

from ytmusic_local import lyrics as lyrics_module
from ytmusic_local.lyrics import Lyrics, fetch_lyrics, lrc_path, write_lrc

SYNCED = "[00:12.00] Dans la jungle, terrible jungle\n"


@pytest.fixture
def lrclib(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Fake LRCLIB: answers with state["body"] or raises state["error"], records the URL."""
    state: dict[str, Any] = {"body": {}, "error": None, "url": None}

    def fake_urlopen(request: Any, timeout: int) -> io.BytesIO:
        state["url"] = request.full_url
        state["user_agent"] = request.get_header("User-agent")
        if state["error"]:
            raise state["error"]
        return io.BytesIO(json.dumps(state["body"]).encode())

    monkeypatch.setattr(lyrics_module.urllib.request, "urlopen", fake_urlopen)
    return state


def test_fetch_sends_artist_title_album_duration(lrclib: dict[str, Any]) -> None:
    lrclib["body"] = {"syncedLyrics": SYNCED, "plainLyrics": "Dans la jungle"}

    result = fetch_lyrics("Pow Wow", "Le lion est mort ce soir", "Regagner Les Plaines", 178.6)

    assert result == Lyrics(synced=SYNCED, plain="Dans la jungle")
    query = urllib.parse.parse_qs(urllib.parse.urlparse(lrclib["url"]).query)
    assert query == {
        "artist_name": ["Pow Wow"],
        "track_name": ["Le lion est mort ce soir"],
        "album_name": ["Regagner Les Plaines"],
        "duration": ["179"],
    }
    assert lrclib["user_agent"].startswith("music-assistant-ytmusic-local")


def test_fetch_without_album_sends_empty_album(lrclib: dict[str, Any]) -> None:
    lrclib["body"] = {"plainLyrics": "Dans la jungle"}

    result = fetch_lyrics("Pow Wow", "Le lion est mort ce soir", None, 179)

    assert result == Lyrics(synced=None, plain="Dans la jungle")
    assert "album_name=&" in lrclib["url"]


@pytest.mark.parametrize(
    "body", [{"instrumental": True, "plainLyrics": "x"}, {"syncedLyrics": None, "plainLyrics": ""}]
)
def test_fetch_returns_none_for_instrumental_or_empty(lrclib: dict[str, Any], body: dict) -> None:
    lrclib["body"] = body

    assert fetch_lyrics("A", "B", None, 100) is None


def test_fetch_returns_none_when_not_found(lrclib: dict[str, Any]) -> None:
    lrclib["error"] = urllib.error.HTTPError("https://lrclib.net", 404, "Not Found", None, None)  # type: ignore[arg-type]

    assert fetch_lyrics("A", "B", None, 100) is None


def test_fetch_skips_unknown_duration(lrclib: dict[str, Any]) -> None:
    assert fetch_lyrics("A", "B", None, 0) is None
    assert lrclib["url"] is None


def test_write_lrc_next_to_audio_file(tmp_path: Path) -> None:
    audio = tmp_path / "Le lion est mort ce soir.opus"

    target = write_lrc(audio, SYNCED.rstrip("\n"))

    assert target == lrc_path(audio) == tmp_path / "Le lion est mort ce soir.lrc"
    assert target.read_text(encoding="utf-8") == SYNCED
