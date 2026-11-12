import math

from lyrics_dataset.lrc import Line
from lyrics_dataset.verify import Window, metrics

LINES = [Line(float(i), float(i + 1), f"l{i}") for i in range(10)]


def test_metrics_counts_unaligned_lines_as_misses():
    aligned = [i + 0.1 for i in range(8)] + [None, 9 + 2.0]
    m = metrics(LINES, aligned, 0.5, Window(0.5, 0.5))
    assert (m.n_aligned, m.frac_within) == (9, 0.8)
    assert math.isclose(m.median_abs_s, 0.1)


def test_window_accepts_early_lines_and_rejects_late_ones():
    early = metrics(LINES, [i + 0.45 for i in range(10)], 0.5)  # LRC 0.45s ahead
    assert early.frac_within == 1.0 and math.isclose(early.median_signed_s, 0.45)
    late = metrics(LINES, [i - 0.2 for i in range(10)], 0.5)  # LRC 0.2s behind
    assert late.frac_within == 0.0
    jitter = metrics(LINES, [i - 0.05 for i in range(10)], 0.5)  # aligner jitter
    assert jitter.frac_within == 1.0
    assert metrics(LINES, [i + 0.6 for i in range(10)], 0.5).frac_within == 0.0


def test_metrics_nothing_aligned():
    m = metrics(LINES, [None] * 10, 0.0)
    assert m.frac_within == 0 and m.median_abs_s == math.inf


def test_settled_skips_fresh_files(tmp_path):
    import os
    import time

    from lyrics_dataset.pipeline import settled

    f = tmp_path / "a.flac"
    assert not settled(f)
    f.write_bytes(b"x")
    assert not settled(f)
    old = time.time() - 120
    os.utime(f, (old, old))
    assert settled(f)
