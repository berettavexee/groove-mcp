"""Tests for the playlist builder."""

import csv
from itertools import pairwise
from pathlib import Path

import pytest

from groove_mcp import config, playlist
from groove_mcp.config import settings
from groove_mcp.errors import NotFoundError, UpstreamUnavailableError

DEEZER = "https://api.deezer.com"
NAMES = {1: "Alpha", 2: "Bravo", 3: "Charlie", 4: "Delta"}


def track(artist_id, number, title=None, duration=240, **extra):
    return {
        "id": artist_id * 1000 + number,
        "title": title or f"Song {number}",
        "duration": duration,
        "readable": True,
        "artist": {"id": artist_id, "name": NAMES[artist_id]},
        "album": {"id": artist_id, "title": "Album"},
        **extra,
    }


@pytest.fixture
def catalog(api):
    """Four artists with 20 tracks each; the first one is similar to the others."""
    artists = [{"id": i, "name": n, "nb_fan": 10} for i, n in NAMES.items()]
    api.add(f"{DEEZER}/search/artist", {"data": artists})
    api.add(f"{DEEZER}/artist/1/related", {"data": artists[1:]})
    for i in NAMES:
        api.add(f"{DEEZER}/artist/{i}/top", {"data": [track(i, n) for n in range(20)]})
        for n in range(20):
            api.add(
                f"{DEEZER}/track/{i * 1000 + n}", {"id": n, "isrc": f"FR{i:03}{n:07}"}
            )
    return api


def artists_of(result):
    return [line.split(" - ")[0] for line in result["tracks"]]


async def test_similar_artists_are_added_and_alternate(catalog):
    result = await playlist.build(["alpha"], 120)

    assert result["track_count"] == 30
    assert result["duration"] == "2:00:00"
    # The artist asked for has twice as many tracks as each similar one.
    assert result["tracks_per_artist"] == {
        "Alpha": 12, "Bravo": 6, "Charlie": 6, "Delta": 6
    }  # fmt: skip
    assert all(a != b for a, b in pairwise(artists_of(result)))
    assert result["tracks"][0] == "Alpha - Song 0 (4:00)"


async def test_the_list_of_artists_can_be_final(catalog):
    result = await playlist.build(
        ["Alpha", "Bravo", "Charlie"], 64, similar=0, favorites=["charlie"]
    )

    assert result["tracks_per_artist"] == {"Charlie": 8, "Alpha": 4, "Bravo": 4}
    assert not [u for u in catalog.urls() if u.endswith("/related")]


async def test_excluded_artists(catalog):
    result = await playlist.build(["Alpha", "Bravo"], 60, exclude=["BRAVO", "Delta"])

    assert set(artists_of(result)) == {"Alpha", "Charlie"}
    with pytest.raises(ValueError, match="excluded"):
        await playlist.build(["Alpha"], exclude=["alpha"])


async def test_unwanted_tracks_are_skipped(api):
    api.add(f"{DEEZER}/search/artist", {"data": [{"id": 1, "name": "Alpha"}]})
    api.add(f"{DEEZER}/artist/1/top", {"data": [
        track(1, 1, "Hit (2026 Ver)"),
        track(1, 2, "Hit"),
        track(1, 3, "Other (Live at Home)"),
        track(1, 4, "Other - Remix"),
        track(1, 5, "Encore", album={"id": 2, "title": "Live in Paris"}),
        track(1, 6, "Blocked", readable=False),
        track(1, 7, "Interlude", duration=30),
        track(1, 8, "Concert", duration=3000),
        track(1, 9, "Guest", artist={"id": 2, "name": "Bravo"}),
        track(1, 10, "Live Forever"),
        track(1, 11, "Classic (Album Version)"),
    ]})  # fmt: skip

    result = await playlist.build(["Alpha"], 60, similar=0, save=False)

    assert result["tracks"] == [
        "Alpha - Hit (2026 Ver) (4:00)",
        "Alpha - Live Forever (4:00)",
        "Alpha - Classic (Album Version) (4:00)",
    ]
    assert "Not enough tracks" in result["notes"][0]
    assert "file" not in result


async def test_the_duration_is_as_close_as_possible():
    def total(target, *durations):
        pool = [track(1, n, duration=d) for n, d in enumerate(durations)]
        return sum(t["duration"] for t in playlist._arrange([(1, pool)], target))

    assert total(600, 250, 250, 250) == 500  # 100 s short rather than 150 s over
    assert total(700, 250, 250, 250) == 750
    assert total(60, 250) == 250  # never empty


async def test_the_file_can_be_imported(catalog):
    result = await playlist.build(["Alpha"], 20, name="Été / J-Rock")

    path = Path(result["file"])
    assert path.parent == Path(settings.playlist_dir)
    assert path.name == "Été J-Rock.csv"
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert len(rows) == result["track_count"] == 5
    assert rows[0] == {
        "title": "Song 0",
        "artist": "Alpha",
        "album": "Album",
        "isrc": "FR0010000000",
        "duration": "4:00",
        "deezer_url": "https://www.deezer.com/track/1000",
    }


@pytest.mark.parametrize("name", ["../../evil", "/etc/evil", "..", ".hidden", "\0"])
async def test_the_file_stays_in_its_folder(catalog, name):
    result = await playlist.build(["Alpha"], 10, name=name)

    path = Path(result["file"])
    assert path.parent == Path(settings.playlist_dir)
    assert not path.name.startswith(".")


async def test_an_existing_file_is_kept(catalog):
    first = await playlist.build(["Alpha"], 10, name="Mix")
    before = Path(first["file"]).read_bytes()
    second = await playlist.build(["Bravo"], 20, name="Mix", similar=0)

    assert Path(second["file"]).name == "Mix (2).csv"
    assert Path(first["file"]).read_bytes() == before


async def test_a_failed_write_does_not_lose_the_playlist(
    catalog, monkeypatch, tmp_path
):
    (tmp_path / "file").write_text("")
    monkeypatch.setattr(settings, "playlist_dir", str(tmp_path / "file"))

    result = await playlist.build(["Alpha"], 10)

    assert result["tracks"]
    assert "could not be written" in result["notes"][0]


async def test_unknown_artists_are_reported(catalog):
    result = await playlist.build(["Alpha", "Brav"], 20, similar=0)
    unknown = await playlist.build(["Alpha", "Zzz"], 20, similar=0)

    assert "Bravo" in result["tracks_per_artist"]  # close enough
    assert unknown["not_found"] == [{"name": "Zzz"}]
    with pytest.raises(NotFoundError, match="Zzz"):
        await playlist.build(["Zzz"])
    with pytest.raises(ValueError, match="at least one"):
        await playlist.build([" "])


async def test_partial_failures_are_tolerated(api):
    artists = [{"id": i, "name": n} for i, n in NAMES.items()]
    api.add(f"{DEEZER}/search/artist", {"data": artists})
    api.add(f"{DEEZER}/artist/1/related", status=503)
    api.add(f"{DEEZER}/artist/1/top", {"data": [track(1, n) for n in range(5)]})
    api.add(f"{DEEZER}/artist/2/top", status=503)
    api.add("*", status=503)  # details of the tracks, hence the ISRCs

    result = await playlist.build(["Alpha", "Bravo"], 10, similar=0)

    assert result["tracks_per_artist"] == {"Alpha": 2}
    assert ",Album,,4:00," in Path(result["file"]).read_text()
    with pytest.raises(UpstreamUnavailableError):
        await playlist.build(["Bravo"], 10, similar=0)


def test_music_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert config.music_dir() == tmp_path

    (tmp_path / "Musique").mkdir()
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config" / "user-dirs.dirs").write_text(
        'XDG_MUSIC_DIR="$HOME/Musique"\n'
    )
    assert config.music_dir() == tmp_path / "Musique"
