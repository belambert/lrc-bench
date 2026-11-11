"""Parse LRC synced lyrics into timed lines."""

import re
from dataclasses import dataclass

_TS = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
_WORD_TS = re.compile(r"<\d+:\d+(?:\.\d+)?>")  # enhanced-LRC word stamps


@dataclass
class Line:
    start: float
    end: float
    text: str


def parse(lrc: str, duration: float) -> list[Line]:
    """Return sung lines in time order; a line ends where the next (or a gap) starts."""
    stamped: list[tuple[float, str]] = []
    for raw in lrc.splitlines():
        stamps, rest = [], raw.strip()
        while m := _TS.match(rest):
            stamps.append(int(m.group(1)) * 60 + float(m.group(2)))
            rest = rest[m.end() :]
        text = _WORD_TS.sub("", rest).strip()
        stamped += [(t, text) for t in stamps]
    stamped.sort(key=lambda x: x[0])

    # blank lines mark instrumental gaps: they end the previous line, then drop
    ends = [t for t, _ in stamped[1:]] + [duration]
    return [Line(t, e, s) for (t, s), e in zip(stamped, ends) if s]
