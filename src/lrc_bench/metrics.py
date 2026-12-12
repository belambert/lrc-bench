"""The benchmark's scoring window for predicted line starts."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Window:
    """Offsets (predicted start minus reference start) that count as a good line.

    A line shown slightly before it's sung reads fine; one shown after the
    singer starts reads wrong, so the window is lopsided. The small late
    allowance absorbs a system's own jitter (frame size, onset bias).
    """

    early_s: float = 0.5
    late_s: float = 0.1

    def ok(self, off: float) -> bool:
        return -self.late_s <= off <= self.early_s


GOOD = Window()
