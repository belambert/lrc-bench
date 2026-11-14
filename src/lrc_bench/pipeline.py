"""Pipeline stages; each reads and writes JSONL in a data directory so runs resume."""

import json
import logging
import time
from collections.abc import Iterable, Iterator
from dataclasses import asdict
from pathlib import Path

from . import card, decisions, lrc, lrclib, match, spotify
from .lrclib import Record
from .spotify import Track

log = logging.getLogger("lrc_bench")

TRACKS, CANDIDATES, ALIGNMENTS, DATASET = (
    "tracks.jsonl",
    "candidates.jsonl",
    "alignments.jsonl",
    "dataset.jsonl",
)
# demucs models whose vocals stems can stand in for the recordings
SEPARATORS = ("htdemucs", "htdemucs_ft")


def fetch_tracks(playlist: str, data: Path) -> int:
    tracks = spotify.playlist_tracks(playlist)
    write(data / TRACKS, (asdict(t) for t in tracks))
    return len(tracks)


def find_candidates(data: Path, tol_s: float, pause_s: float = 0.5) -> tuple[int, int]:
    """Search LRCLIB per track, resuming a partial run; returns (with candidates, total).

    Results are appended as they arrive; delete candidates.jsonl to redo them
    (e.g. after changing tol_s).
    """
    out = data / CANDIDATES
    done = {r["track"]["id"] for r in read(out)} if out.exists() else set()
    for t in map(lambda d: Track(**d), read(data / TRACKS)):
        if t.id in done:
            continue
        cands = match.candidates(t, lrclib.search(t.title, t.artists[0]), tol_s)
        append(out, {"track": asdict(t), "candidates": [asdict(c) for c in cands]})
        time.sleep(pause_s)  # be polite to a free api
    rows = list(read(out))
    return sum(bool(r["candidates"]) for r in rows), len(rows)


def wanted(data: Path) -> list[str]:
    """Track IDs with at least one candidate; only these are worth recording."""
    return [r["track"]["id"] for r in read(data / CANDIDATES) if r["candidates"]]


def record(
    data: Path, audio: Path, retries: int = 1, limit: int | None = None
) -> tuple[int, list[str]]:
    """Record wanted tracks with spt-dl; returns (recorded, failed IDs)."""
    from spt_dl import Client, Incomplete, Unavailable

    client = Client()
    client.preflight()
    ok, failed = 0, []
    ids = wanted(data)[:limit]
    for n, tid in enumerate(ids, 1):
        for attempt in range(retries + 1):
            try:
                client.record(tid, out_dir=audio)
                ok += 1
                break
            except Unavailable as e:
                log.warning("[%d/%d] %s unavailable: %s", n, len(ids), tid, e)
                failed.append(tid)
                break
            except Incomplete as e:
                log.warning(
                    "[%d/%d] %s incomplete (try %d): %s",
                    n,
                    len(ids),
                    tid,
                    attempt + 1,
                    e,
                )
        else:
            failed.append(tid)
    return ok, failed


def align(data: Path, audio: Path, device: str) -> tuple[int, int]:
    """Align every candidate of each recorded track; returns (aligned now, missing audio)."""
    from .verify import Aligner

    out = data / ALIGNMENTS
    done = {r["track_id"] for r in read(out)} if out.exists() else set()
    todo = [
        r
        for r in read(data / CANDIDATES)
        if r["candidates"] and r["track"]["id"] not in done
    ]
    have = [r for r in todo if settled(audio / f"{r['track']['id']}.flac")]
    if not have:
        return 0, len(todo)

    al = Aligner(device)
    for n, r in enumerate(have, 1):
        t = Track(**r["track"])
        wav = al.vocals(audio / f"{t.id}.flac")
        res = []
        for c in map(lambda d: Record(**d), r["candidates"]):
            starts, score = al.align(
                wav, lrc.parse(c.synced or "", t.duration_ms / 1000)
            )
            res.append({"lrclib_id": c.id, "aligned": starts, "score": score})
        append(out, {"track_id": t.id, "candidates": res})
        log.info("[%d/%d] aligned %s", n, len(have), t.title)
    return len(have), len(todo) - len(have)


def settled(path: Path, quiet_s: float = 60.0) -> bool:
    """The file exists and hasn't changed lately; spt-dl encodes in place while recording."""
    return path.exists() and time.time() - path.stat().st_mtime >= quiet_s


def separate(data: Path, audio: Path, out: Path, model: str, device: str) -> int:
    """Write the vocals stem of each dataset track's recording to out; returns how many new."""
    import soundfile as sf

    from .verify import Separator

    todo = [
        r["spotify_track_id"]
        for r in read(data / DATASET)
        if not (out / f"{r['spotify_track_id']}.flac").exists()
    ]
    if not todo:
        return 0

    out.mkdir(parents=True, exist_ok=True)
    sep = Separator(model, device)
    for n, tid in enumerate(todo, 1):
        voc = sep.vocals(audio / f"{tid}.flac").clamp(-1, 1)
        # write aside and rename, so an interrupted run never leaves a partial stem
        part = out / f"{tid}.part.flac"
        sf.write(part, voc.T.numpy(), sep.sr, format="FLAC", subtype="PCM_24")
        part.rename(out / f"{tid}.flac")
        log.info("[%d/%d] separated %s", n, len(todo), tid)
    return len(todo)


def build(root: Path) -> tuple[int, int]:
    """Write every playlist's accepted versions to root/dataset.jsonl.

    Returns (accepted, reviewed) over unique tracks. A track reviewed in
    several playlists keeps its most recent decision.
    """
    latest: dict[str, tuple[str, int | None, dict]] = {}  # tid -> (at, lid, cands)
    aligned: dict[str, dict[int, dict]] = {}
    for pl in playlists(root):
        cands = {r["track"]["id"]: r for r in read(pl / CANDIDATES)}
        for tid, (lid, at) in decisions.latest_timed(pl).items():
            if tid not in latest or at > latest[tid][0]:
                latest[tid] = (at, lid, cands[tid])
        for tid, by_lid in alignments(pl).items():
            aligned.setdefault(tid, {}).update(by_lid)

    rows = []
    for at, lid, c in latest.values():
        if lid is not None:
            r = next(Record(**d) for d in c["candidates"] if d["id"] == lid)
            rows.append(row(Track(**c["track"]), r))
    write(root / DATASET, rows)
    for v in card.VARIANTS:
        card_path(root, v).write_text(card.render(rows, len(latest), aligned, v))
    return len(rows), len(latest)


def card_path(data: Path, variant: str | None = None) -> Path:
    """Where build writes a card variant: README.md, or README.<variant>.md."""
    return data / (f"README.{variant}.md" if variant else "README.md")


def alignments(data: Path) -> dict[str, dict[int, dict]]:
    """Map track ID to LRCLIB ID to that candidate's alignment, if aligned."""
    path = data / ALIGNMENTS
    if not path.exists():
        return {}
    return {
        a["track_id"]: {c["lrclib_id"]: c for c in a["candidates"]} for a in read(path)
    }


def playlists(root: Path) -> list[Path]:
    """Playlist data directories under root, or root itself if it is one."""
    if (root / CANDIDATES).exists():
        return [root]
    return sorted(p for p in root.iterdir() if (p / CANDIDATES).exists())


def row(t: Track, r: Record) -> dict:
    lines = lrc.parse(r.synced or "", t.duration_ms / 1000)
    return {
        "spotify_track_id": t.id,
        "title": t.title,
        "artists": t.artists,
        "duration_ms": t.duration_ms,
        "lrclib_id": r.id,
        "lrclib_track_name": r.track_name,
        "lrclib_artist_name": r.artist_name,
        "lrclib_album_name": r.album_name,
        "lrclib_duration_s": r.duration,
        "synced_lyrics": r.synced,
        "lines": [{"start": l.start, "end": l.end, "text": l.text} for l in lines],
    }


def push(
    data: Path,
    repo: str,
    private: bool,
    audio: Path | None = None,
    variant: str | None = None,
) -> int:
    """Upload dataset.jsonl and its card; with `audio`, embed each track's FLAC from it.

    `variant` names the card describing that audio (see card.VARIANTS).
    """
    from datasets import Audio, Dataset
    from huggingface_hub import HfApi

    rows = list(read(data / DATASET))
    ds = Dataset.from_list(rows)
    if audio is not None:
        paths = [audio / f"{r['spotify_track_id']}.flac" for r in rows]
        if missing := [p.name for p in paths if not p.exists()]:
            raise FileNotFoundError(
                f"no recording for {len(missing)} tracks: {missing}"
            )
        # pushing embeds the FLAC bytes unchanged; decoding only happens on load
        ds = ds.add_column("audio", [str(p) for p in paths]).cast_column(
            "audio", Audio()
        )
    ds.push_to_hub(repo, private=private)
    # push_to_hub writes a bare card; replace it with the generated one
    HfApi().upload_file(
        path_or_fileobj=card_path(data, variant),
        path_in_repo="README.md",
        repo_id=repo,
        repo_type="dataset",
        commit_message="Update dataset card",
    )
    return len(rows)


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
