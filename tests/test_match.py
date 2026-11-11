from lyrics_dataset.lrclib import Record
from lyrics_dataset.match import artist_ok, candidates, norm_title
from lyrics_dataset.spotify import Track

T = Track("x" * 22, "Stop The Wedding! - Radio Edit", ["Ashe"], 198_840)


def rec(
    id, dur, synced="[00:01.00] hi", title="Stop The Wedding!", artist="Ashe", **kw
):
    return Record(id, title, artist, "", dur, kw.get("instrumental", False), synced)


def test_candidates_strict_duration_and_filters():
    recs = [
        rec(1, 198.0),
        rec(2, 199.0, synced="[00:01.20] hi"),
        rec(3, 200.0),  # too far
        rec(4, 199.0, synced=None),  # plain only
        rec(5, 199.0, instrumental=True),
        rec(6, 199.0, title="Ashe - Stop The Wedding!", synced="[00:02.00] x"),
        rec(7, 198.0, artist="Someone Else", synced="[00:03.00] y"),
        rec(8, 199.0),  # same text as 1, closer duration wins
    ]
    assert [c.id for c in candidates(T, recs)] == [2, 8]


def test_norm_title():
    assert norm_title("Café (feat. X) - Remastered 2011") == "cafe"
    assert norm_title("Stay With Me") == "stay with me"


def test_artist_ok_whole_words():
    assert artist_ok(["Tyler, The Creator"], "Tyler, The Creator & Kali Uchis")
    assert not artist_ok(["Ashe"], "Asher")


def test_retry_after():
    from lyrics_dataset.lrclib import retry_after

    assert retry_after("7", 0) == 7.0
    assert [retry_after(None, n) for n in range(3)] == [5.0, 10.0, 20.0]
    assert retry_after("Wed, 21 Oct 2026 07:28:00 GMT", 9) == 120.0
