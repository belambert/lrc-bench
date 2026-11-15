"""A playlist's data directory: its JSONL files and helpers for reading them."""

import json
import time
from collections.abc import Iterable, Iterator
from pathlib import Path

TRACKS, CANDIDATES, ALIGNMENTS, DATASET = (
    "tracks.jsonl",
    "candidates.jsonl",
    "alignments.jsonl",
    "dataset.jsonl",
)


def playlists(root: Path) -> list[Path]:
    """Playlist data directories under root, or root itself if it is one."""
    if (root / CANDIDATES).exists():
        return [root]
    return sorted(p for p in root.iterdir() if (p / CANDIDATES).exists())


def alignments(data: Path) -> dict[str, dict[int, dict]]:
    """Map track ID to LRCLIB ID to that candidate's alignment, if aligned."""
    path = data / ALIGNMENTS
    if not path.exists():
        return {}
    return {
        a["track_id"]: {c["lrclib_id"]: c for c in a["candidates"]} for a in read(path)
    }


def settled(path: Path, quiet_s: float = 60.0) -> bool:
    """The file exists and hasn't changed lately; spt-dl encodes in place while recording."""
    return path.exists() and time.time() - path.stat().st_mtime >= quiet_s


def read(path: Path) -> Iterator[dict]:
    with open(path) as f:
        yield from (json.loads(l) for l in f if l.strip())


def write(path: Path, rows: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)


def append(path: Path, r: dict) -> None:
    with open(path, "a") as f:
        f.write(json.dumps(r) + "\n")
