"""Collection stages; each reads and writes JSONL in a data directory so runs resume."""

import logging
import time
from dataclasses import asdict
from pathlib import Path

from . import lrc, lrclib, match, spotify
from .lrclib import Record
from .spotify import Track
from .store import ALIGNMENTS, CANDIDATES, DATASET, TRACKS, append, read, settled, write

log = logging.getLogger("lrc_bench")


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
    from .align import Aligner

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


def separate(data: Path, audio: Path, out: Path, model: str, device: str) -> int:
    """Write the vocals stem of each dataset track's recording to out; returns how many new."""
    import soundfile as sf

    from .align import Separator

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
        sf.write(part, voc.T.numpy(), sep.sr, format="FLAC", subtype="PCM_16")
        part.rename(out / f"{tid}.flac")
        log.info("[%d/%d] separated %s", n, len(todo), tid)
    return len(todo)
