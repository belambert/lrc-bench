import os
import time

import pytest

from lrc_bench import store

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
    store.write(
        d / store.CANDIDATES,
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
