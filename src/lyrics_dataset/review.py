"""Write a local HTML player for checking LRC timings against the recordings by ear."""

import json
import os
from importlib.resources import files
from pathlib import Path

from . import lrc, pipeline
from .verify import Thresholds, metrics, passes


def write_player(data: Path, audio: Path, th: Thresholds) -> Path:
    """Write data/player.html; it plays the local FLACs, so it never leaves this machine."""
    cands = {r["track"]["id"]: r for r in pipeline.read(data / pipeline.CANDIDATES)}
    tracks = []
    for a in pipeline.read(data / pipeline.ALIGNMENTS):
        c = cands[a["track_id"]]
        t, recs = c["track"], {r["id"]: r for r in c["candidates"]}
        versions = []
        for res in a["candidates"]:
            lines = lrc.parse(recs[res["lrclib_id"]]["synced"], t["duration_ms"] / 1000)
            m = metrics(lines, res["aligned"], res["score"], th.line_tol_s)
            versions.append(
                {
                    "id": res["lrclib_id"],
                    "pass": passes(m, th),
                    "frac": m.frac_within,
                    "median": m.median_abs_s,
                    "lines": [
                        [l.start, l.end, l.text, s]
                        for l, s in zip(lines, res["aligned"])
                    ],
                }
            )
        versions.sort(key=lambda v: (-v["frac"], v["median"]))
        tracks.append(
            {
                "id": t["id"],
                "title": t["title"],
                "artist": ", ".join(t["artists"]),
                "src": os.path.relpath(audio / f"{t['id']}.flac", data),
                "versions": versions,
            }
        )

    out = data / "player.html"
    page = files(__package__).joinpath("player.html").read_text()
    out.write_text(
        page.replace("__DATA__", json.dumps({"tol": th.line_tol_s, "tracks": tracks}))
    )
    return out
