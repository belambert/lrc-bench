import math

from lyrics_dataset.lrc import Line
from lyrics_dataset.verify import Thresholds, metrics, passes

LINES = [Line(float(i), float(i + 1), f"l{i}") for i in range(10)]


def test_metrics_counts_unaligned_lines_as_misses():
    aligned = [i + 0.1 for i in range(8)] + [None, 9 + 2.0]
    m = metrics(LINES, aligned, 0.5, tol=0.5)
    assert (m.n_aligned, m.frac_within) == (9, 0.8)
    assert math.isclose(m.median_abs_s, 0.1)


def test_passes_ignores_lines_far_off():
    # aligner lost its place for 4 lines; the other 6 are near-exact
    aligned = [i + 0.05 for i in range(6)] + [i + 9.0 for i in range(6, 10)]
    m = metrics(LINES, aligned, 0.5, tol=Thresholds.line_tol_s)
    assert m.frac_within == 0.6 and passes(m, Thresholds())


def test_passes_rejects_systematic_offset():
    m = metrics(LINES, [i + 0.45 for i in range(10)], 0.5, tol=Thresholds.line_tol_s)
    assert m.frac_within == 0.0 and not passes(m, Thresholds())


def test_metrics_nothing_aligned():
    m = metrics(LINES, [None] * 10, 0.0, tol=0.5)
    assert m.frac_within == 0 and not passes(m, Thresholds())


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
