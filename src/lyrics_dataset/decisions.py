"""Manual review decisions: an append-only log where each track's latest entry wins.

An entry's `lrclib_id` is the accepted LRCLIB version, or None when no version
is good. Keeping the full history makes changing your mind safe.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

DECISIONS = "decisions.jsonl"


def latest(data: Path) -> dict[str, int | None]:
    """Map track ID to its current decision; tracks never reviewed are absent."""
    path = data / DECISIONS
    if not path.exists():
        return {}
    out: dict[str, int | None] = {}
    with open(path) as f:
        for line in filter(str.strip, f):
            d = json.loads(line)
            out[d["track_id"]] = d["lrclib_id"]
    return out


def record(data: Path, track_id: str, lrclib_id: int | None) -> None:
    entry = {
        "track_id": track_id,
        "lrclib_id": lrclib_id,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    with open(data / DECISIONS, "a") as f:
        f.write(json.dumps(entry) + "\n")
