from conftest import LRC1, LRC2, TID, TID2, cand

from lrc_bench import dataset, decisions, store


def test_build_writes_only_accepted(data):
    d, _ = data
    decisions.record(d, TID, 2)
    assert dataset.build(d) == (1, 1)
    (row,) = store.read(d / store.DATASET)
    assert row["lrclib_id"] == 2 and row["lines"][0] == {
        "start": 1.3,
        "end": 2.3,
        "text": "one",
    }

    decisions.record(d, TID, None)
    assert dataset.build(d) == (0, 1)


def test_build_combines_playlists_latest_decision_wins(tmp_path):
    track = lambda tid: {
        "id": tid,
        "title": "T",
        "artists": ["A"],
        "duration_ms": 10_000,
    }
    TID3 = "c" * 22
    for name, tids in [("p1", [TID, TID2]), ("p2", [TID, TID3])]:
        store.write(
            tmp_path / name / store.CANDIDATES,
            [
                {"track": track(t), "candidates": [cand(1, LRC1), cand(2, LRC2)]}
                for t in tids
            ],
        )
    entry = lambda tid, lid, at: {"track_id": tid, "lrclib_id": lid, "at": at}
    store.write(
        tmp_path / "p1" / decisions.DECISIONS,
        [
            entry(TID, 1, "2026-11-11T10:00:00+00:00"),
            entry(TID2, None, "2026-11-11T10:01:00+00:00"),
        ],
    )
    store.write(
        tmp_path / "p2" / decisions.DECISIONS,
        [
            entry(TID, 2, "2026-11-11T11:00:00+00:00"),  # later: overrides p1's choice
            entry(TID3, 1, "2026-11-11T11:01:00+00:00"),
        ],
    )

    assert dataset.build(tmp_path) == (2, 3)  # TID2 rejected
    rows = {
        r["spotify_track_id"]: r["lrclib_id"]
        for r in store.read(tmp_path / store.DATASET)
    }
    assert rows == {TID: 2, TID3: 1}


def test_build_writes_card_with_baseline(data):
    d, _ = data
    store.write(
        d / store.ALIGNMENTS,
        [
            {
                "track_id": TID,
                "candidates": [{"lrclib_id": 2, "aligned": [1.5, 1.0], "score": 0.3}],
            }
        ],
    )
    decisions.record(d, TID, 2)
    dataset.build(d)
    card = dataset.card_path(d).read_text()
    assert "pretty_name: LRC-Bench" in card and "$" not in card
    assert "| Tracks | 1 |" in card and "| Lyric lines | 2 |" in card
    # offsets +0.2 (in window) and -1.3 (late): half the lines
    assert "| Lines in window | 50.0% |" in card


def test_build_writes_audio_card_variant(data):
    d, _ = data
    decisions.record(d, TID, 2)
    dataset.build(d)
    plain, audio, vocals = (
        dataset.card_path(d, v).read_text() for v in (None, "mix", "htdemucs_ft")
    )
    assert "pretty_name: LRC-Bench\n" in plain and "Audio is not included" in plain
    assert "| `audio`" not in plain and "- audio\n" not in plain
    assert "pretty_name: LRC-Bench Audio" in audio and "| `audio`" in audio
    assert "Audio is not included" not in audio and "$" not in audio
    assert "pretty_name: LRC-Bench Vocals (htdemucs_ft)" in vocals
    assert "Demucs `htdemucs_ft`" in vocals and "$" not in vocals
