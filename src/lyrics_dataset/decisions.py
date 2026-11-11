"""Manual review state, kept in append-only logs where the latest entry wins.

decisions.jsonl holds each track's decision: the accepted LRCLIB version, or
None when no version is good. marks.jsonl holds versions marked not good while
comparing; they don't affect the dataset. Keeping the history makes changing
your mind safe.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

DECISIONS, MARKS = "decisions.jsonl", "marks.jsonl"


def latest(data: Path) -> dict[str, int | None]:
    """Map track ID to its current decision; tracks never reviewed are absent."""
    return {tid: lid for tid, (lid, _) in latest_timed(data).items()}


def latest_timed(data: Path) -> dict[str, tuple[int | None, str]]:
    """Like latest(), with each decision's ISO timestamp."""
    path = data / DECISIONS
    if not path.exists():
        return {}
    out: dict[str, tuple[int | None, str]] = {}
    with open(path) as f:
        for line in filter(str.strip, f):
            d = json.loads(line)
            out[d["track_id"]] = (d["lrclib_id"], d["at"])
    return out


def record(data: Path, track_id: str, lrclib_id: int | None) -> None:
    _append(data / DECISIONS, {"track_id": track_id, "lrclib_id": lrclib_id})


def bad_versions(data: Path) -> dict[str, set[int]]:
    """Map track ID to the versions currently marked not good."""
    path = data / MARKS
    if not path.exists():
        return {}
    out: dict[str, set[int]] = {}
    with open(path) as f:
        for line in filter(str.strip, f):
            d = json.loads(line)
            s = out.setdefault(d["track_id"], set())
            (s.add if d["bad"] else s.discard)(d["lrclib_id"])
    return out


def mark(data: Path, track_id: str, lrclib_id: int, bad: bool) -> None:
    _append(data / MARKS, {"track_id": track_id, "lrclib_id": lrclib_id, "bad": bad})


def _append(path: Path, entry: dict) -> None:
    entry["at"] = datetime.now(UTC).isoformat(timespec="seconds")
    with open(path, "a") as f:
        f.write(json.dumps(entry) + "\n")
