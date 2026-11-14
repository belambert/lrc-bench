import os
import time

import pytest

from lrc_bench import decisions, pipeline, review

TID, TID2 = "a" * 22, "b" * 22
LRC1 = "[00:01.00] one\n[00:02.00] two"
LRC2 = "[00:01.30] one\n[00:02.30] two"


def cand(id, synced):
    return {
        "id": id,
        "track_name": "T",
        "artist_name": "A",
        "album_name": "Alb",
        "duration": 10.0,
        "instrumental": False,
        "synced": synced,
    }


@pytest.fixture
def data(tmp_path):
    d, audio = tmp_path / "data", tmp_path / "audio"
    track = lambda tid: {
        "id": tid,
        "title": "T",
        "artists": ["A"],
        "duration_ms": 10_000,
    }
    pipeline.write(
        d / pipeline.CANDIDATES,
        [
            {"track": track(TID), "candidates": [cand(1, LRC1), cand(2, LRC2)]},
            {"track": track(TID2), "candidates": []},
        ],
    )
    audio.mkdir()
    flac = audio / f"{TID}.flac"
    flac.write_bytes(b"x")
    old = time.time() - 120
    os.utime(flac, (old, old))
    return d, audio


def test_decisions_latest_wins(tmp_path):
    assert decisions.latest(tmp_path) == {}
    decisions.record(tmp_path, TID, 1)
    decisions.record(tmp_path, TID2, None)
    decisions.record(tmp_path, TID, 2)
    assert decisions.latest(tmp_path) == {TID: 2, TID2: None}


def test_build_writes_only_accepted(data):
    d, _ = data
    decisions.record(d, TID, 2)
    assert pipeline.build(d) == (1, 1)
    (row,) = pipeline.read(d / pipeline.DATASET)
    assert row["lrclib_id"] == 2 and row["lines"][0] == {
        "start": 1.3,
        "end": 2.3,
        "text": "one",
    }

    decisions.record(d, TID, None)
    assert pipeline.build(d) == (0, 1)


def test_payload_orders_by_alignment_and_reports_status(data):
    d, audio = data
    pipeline.write(
        d / pipeline.ALIGNMENTS,
        [
            {
                "track_id": TID,
                "candidates": [
                    {"lrclib_id": 1, "aligned": [1.8, 2.8], "score": 0.3},  # 0.8s early
                    {"lrclib_id": 2, "aligned": [1.35, 2.3], "score": 0.3},
                ],
            }
        ],
    )
    (t,) = review.payload(d, audio)  # the track without candidates is left out
    assert [v["id"] for v in t["versions"]] == [2, 1]
    assert [v["good"] for v in t["versions"]] == [1.0, 0.0]
    assert t["status"] == "undecided"

    decisions.record(d, TID, None)
    assert review.payload(d, audio)[0]["status"] == "rejected"


def test_payload_works_without_alignments(data):
    (t,) = review.payload(*data)
    assert [v["good"] for v in t["versions"]] == [None, None]
    assert t["versions"][0]["lines"][0] == [1.0, "one", None]


@pytest.mark.parametrize(
    "header,expected",
    [
        (None, None),
        ("bytes=0-", (0, 99)),
        ("bytes=10-19", (10, 19)),
        ("bytes=90-500", (90, 99)),
        ("bytes=-30", (70, 99)),
        ("bytes=-", None),
        ("items=0-5", None),
    ],
)
def test_byte_range(header, expected):
    assert review.byte_range(header, 100) == expected


def test_marks_latest_wins(tmp_path):
    assert decisions.bad_versions(tmp_path) == {}
    decisions.mark(tmp_path, TID, 1, True)
    decisions.mark(tmp_path, TID, 2, True)
    decisions.mark(tmp_path, TID, 1, False)
    assert decisions.bad_versions(tmp_path) == {TID: {2}}


def test_payload_reports_bad_versions(data):
    d, audio = data
    decisions.mark(d, TID, 2, True)
    (t,) = review.payload(d, audio)
    assert {v["id"]: v["bad"] for v in t["versions"]} == {1: False, 2: True}


def test_build_combines_playlists_latest_decision_wins(tmp_path):
    track = lambda tid: {
        "id": tid,
        "title": "T",
        "artists": ["A"],
        "duration_ms": 10_000,
    }
    TID3 = "c" * 22
    for name, tids in [("p1", [TID, TID2]), ("p2", [TID, TID3])]:
        pipeline.write(
            tmp_path / name / pipeline.CANDIDATES,
            [
                {"track": track(t), "candidates": [cand(1, LRC1), cand(2, LRC2)]}
                for t in tids
            ],
        )
    entry = lambda tid, lid, at: {"track_id": tid, "lrclib_id": lid, "at": at}
    pipeline.write(
        tmp_path / "p1" / decisions.DECISIONS,
        [
            entry(TID, 1, "2026-11-11T10:00:00+00:00"),
            entry(TID2, None, "2026-11-11T10:01:00+00:00"),
        ],
    )
    pipeline.write(
        tmp_path / "p2" / decisions.DECISIONS,
        [
            entry(TID, 2, "2026-11-11T11:00:00+00:00"),  # later: overrides p1's choice
            entry(TID3, 1, "2026-11-11T11:01:00+00:00"),
        ],
    )

    assert pipeline.build(tmp_path) == (2, 3)  # TID2 rejected
    rows = {
        r["spotify_track_id"]: r["lrclib_id"]
        for r in pipeline.read(tmp_path / pipeline.DATASET)
    }
    assert rows == {TID: 2, TID3: 1}


def test_build_writes_card_with_baseline(data):
    d, _ = data
    pipeline.write(
        d / pipeline.ALIGNMENTS,
        [
            {
                "track_id": TID,
                "candidates": [{"lrclib_id": 2, "aligned": [1.5, 1.0], "score": 0.3}],
            }
        ],
    )
    decisions.record(d, TID, 2)
    pipeline.build(d)
    card = pipeline.card_path(d).read_text()
    assert "pretty_name: LRC-Bench" in card and "$" not in card
    assert "| Tracks | 1 |" in card and "| Lyric lines | 2 |" in card
    # offsets +0.2 (in window) and -1.3 (late): half the lines
    assert "| Lines in window | 50.0% |" in card


def test_build_writes_audio_card_variant(data):
    d, _ = data
    decisions.record(d, TID, 2)
    pipeline.build(d)
    plain, audio, vocals = (
        pipeline.card_path(d, v).read_text() for v in (None, "mix", "htdemucs_ft")
    )
    assert "pretty_name: LRC-Bench\n" in plain and "Audio is not included" in plain
    assert "| `audio`" not in plain and "- audio\n" not in plain
    assert "pretty_name: LRC-Bench Audio" in audio and "| `audio`" in audio
    assert "Audio is not included" not in audio and "$" not in audio
    assert "pretty_name: LRC-Bench Vocals (htdemucs_ft)" in vocals
    assert "Demucs `htdemucs_ft`" in vocals and "$" not in vocals
