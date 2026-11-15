"""Score aligned line starts against an LRC's own timings."""

import math
import statistics
from dataclasses import dataclass

from .lrc import Line


@dataclass(frozen=True)
class Window:
    """Offsets (aligned start minus LRC start) that count as a good line.

    A line shown slightly before it's sung reads fine; one shown after the
    singer starts reads wrong, so the window is lopsided. The small late
    allowance absorbs the aligner's own jitter (20 ms frames, onset bias).
    """

    early_s: float = 0.5
    late_s: float = 0.1

    def ok(self, off: float) -> bool:
        return -self.late_s <= off <= self.early_s


GOOD = Window()


@dataclass
class Metrics:
    n_lines: int
    n_aligned: int
    frac_within: float  # share of all lines inside the window
    median_abs_s: float
    median_signed_s: float  # positive: the LRC shows the line before it's heard
    score: float  # mean aligner token probability


def metrics(
    lines: list[Line],
    aligned: list[float | None],
    score: float,
    window: Window = GOOD,
) -> Metrics:
    offs = [a - l.start for l, a in zip(lines, aligned) if a is not None]
    if not offs:
        return Metrics(len(lines), 0, 0.0, math.inf, math.inf, score)
    return Metrics(
        n_lines=len(lines),
        n_aligned=len(offs),
        # unalignable lines count against the track
        frac_within=sum(window.ok(o) for o in offs) / len(lines),
        median_abs_s=statistics.median(abs(o) for o in offs),
        median_signed_s=statistics.median(offs),
        score=score,
    )
