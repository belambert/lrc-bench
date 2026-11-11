import pytest

from lyrics_dataset.spotify import parse_ref, parse_track

ID = "37i9dQZF1DXcBWIGoYBM5M"


@pytest.mark.parametrize(
    "ref",
    [ID, f"spotify:playlist:{ID}", f"https://open.spotify.com/playlist/{ID}?si=abc"],
)
def test_parse_ref(ref):
    assert parse_ref(ref, "playlist") == ID


def test_parse_ref_wrong_kind():
    with pytest.raises(ValueError):
        parse_ref(f"spotify:track:{ID}", "playlist")


def test_parse_track():
    ent = {
        "id": ID,
        "title": "T",
        "artists": [{"name": "A"}, {"name": "B"}],
        "duration": 1234,
    }
    t = parse_track(ent)
    assert (t.artists, t.duration_ms) == (["A", "B"], 1234)


def test_playlist_ids_drops_repeats_and_unplayable():
    from lyrics_dataset.spotify import playlist_ids

    t = lambda i, ok=True: {
        "uri": f"spotify:track:{i}",
        "entityType": "track",
        "isPlayable": ok,
    }
    ent = {
        "trackList": [
            t("a"),
            t("b"),
            t("a"),
            t("c", ok=False),
            {"uri": "spotify:episode:e", "entityType": "episode"},
        ]
    }
    assert playlist_ids(ent) == ["a", "b"]
