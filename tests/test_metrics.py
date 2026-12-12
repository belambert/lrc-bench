from lrc_bench.metrics import GOOD


def test_window_is_lopsided():
    assert GOOD.ok(0.45) and GOOD.ok(-0.05)  # slightly early, or within jitter
    assert not GOOD.ok(0.6) and not GOOD.ok(-0.2)
