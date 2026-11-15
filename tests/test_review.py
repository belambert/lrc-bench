import pytest
from conftest import TID

from lrc_bench import decisions, review, store


def test_payload_orders_by_alignment_and_reports_status(data):
    d, audio = data
    store.write(
        d / store.ALIGNMENTS,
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


def test_payload_reports_bad_versions(data):
    d, audio = data
    decisions.mark(d, TID, 2, True)
    (t,) = review.payload(d, audio)
    assert {v["id"]: v["bad"] for v in t["versions"]} == {1: False, 2: True}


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
