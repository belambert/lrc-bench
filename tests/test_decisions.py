from conftest import TID, TID2

from lrc_bench import decisions


def test_decisions_latest_wins(tmp_path):
    assert decisions.latest(tmp_path) == {}
    decisions.record(tmp_path, TID, 1)
    decisions.record(tmp_path, TID2, None)
    decisions.record(tmp_path, TID, 2)
    assert decisions.latest(tmp_path) == {TID: 2, TID2: None}


def test_marks_latest_wins(tmp_path):
    assert decisions.bad_versions(tmp_path) == {}
    decisions.mark(tmp_path, TID, 1, True)
    decisions.mark(tmp_path, TID, 2, True)
    decisions.mark(tmp_path, TID, 1, False)
    assert decisions.bad_versions(tmp_path) == {TID: {2}}
