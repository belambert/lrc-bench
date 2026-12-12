import pytest
from conftest import TID

from lrc_bench import decisions, review


def test_payload_lists_versions_and_reports_status(data):
    d, audio = data
    (t,) = review.payload(d, audio)  # the track without candidates is left out
    assert [v["id"] for v in t["versions"]] == [1, 2]
    assert t["versions"][0]["lines"][0] == [1.0, "one"]
    assert t["status"] == "undecided"

    decisions.record(d, TID, None)
    assert review.payload(d, audio)[0]["status"] == "rejected"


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
