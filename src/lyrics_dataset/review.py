"""Local review server: listen to each recording and pick its correct LRCLIB timings.

It binds to 127.0.0.1, plays the recordings from the local cache, and appends
each decision to decisions.jsonl, so nothing leaves this machine.
"""

import json
import re
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlparse

from . import decisions, lrc, pipeline
from .verify import GOOD, metrics

_AUDIO = re.compile(r"/audio/([A-Za-z0-9]{22})\.flac")
_RANGE = re.compile(r"bytes=(\d*)-(\d*)")
CHUNK = 1 << 16


def serve(data: Path, audio: Path, port: int = 8765, open_browser: bool = True) -> None:
    """Run the review page until interrupted."""
    page = files(__package__).joinpath("player.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/":
                self.send(page, "text/html; charset=utf-8")
            elif path == "/api/tracks":
                # rebuilt per request so new recordings and alignments show on reload
                window = {"early": GOOD.early_s, "late": GOOD.late_s}
                self.send_json({"window": window, "tracks": payload(data, audio)})
            elif m := _AUDIO.fullmatch(path):
                self.send_file(audio / f"{m.group(1)}.flac")
            else:
                self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            if path not in ("/api/decision", "/api/mark"):
                return self.send_error(HTTPStatus.NOT_FOUND)
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            tid, lid = body["track_id"], body["lrclib_id"]
            known = candidate_ids(data)
            # a decision may be None (no version good); a mark always names one
            ok_none = path == "/api/decision" and lid is None
            if tid not in known or not (ok_none or lid in known[tid]):
                return self.send_error(
                    HTTPStatus.BAD_REQUEST, "unknown track or version"
                )
            if path == "/api/decision":
                decisions.record(data, tid, lid)
            elif body["bad"] and decisions.latest(data).get(tid) == lid:
                return self.send_error(
                    HTTPStatus.CONFLICT, "that version is the accepted one"
                )
            else:
                decisions.mark(data, tid, lid, bool(body["bad"]))
            self.send_json({"ok": True})

        def send(self, body: bytes, ctype: str) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, obj: object) -> None:
            self.send(json.dumps(obj).encode(), "application/json")

        def send_file(self, path: Path) -> None:
            """Serve with byte ranges, which browsers need to seek in audio."""
            if not path.exists():
                return self.send_error(HTTPStatus.NOT_FOUND)
            size = path.stat().st_size
            span = byte_range(self.headers.get("Range"), size)
            start, end = span or (0, size - 1)
            self.send_response(HTTPStatus.PARTIAL_CONTENT if span else HTTPStatus.OK)
            self.send_header("Content-Type", "audio/flac")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if span:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            try:
                with open(path, "rb") as f:
                    f.seek(start)
                    left = end - start + 1
                    while left > 0 and (chunk := f.read(min(CHUNK, left))):
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the browser dropped the request after a seek; normal

        def log_message(self, *args) -> None:
            pass  # one line per audio chunk request is noise

    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"reviewing {data} at {url} (ctrl-c to stop)", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def payload(data: Path, audio: Path) -> list[dict]:
    """Every recorded track with candidates, its versions, alignment hints, and status."""
    aligned = alignments(data)
    dec, bad = decisions.latest(data), decisions.bad_versions(data)
    out = []
    for r in pipeline.read(data / pipeline.CANDIDATES):
        t = r["track"]
        if not r["candidates"] or not pipeline.settled(audio / f"{t['id']}.flac"):
            continue
        dur = t["duration_ms"] / 1000
        versions = [
            version(c, dur, aligned.get(t["id"], {}).get(c["id"]))
            | {"bad": c["id"] in bad.get(t["id"], set())}
            for c in r["candidates"]
        ]
        # best aligner agreement first; unaligned versions keep LRCLIB's order
        versions.sort(key=lambda v: -(v["good"] or 0))
        d = dec.get(t["id"])
        out.append(
            {
                "id": t["id"],
                "title": t["title"],
                "artist": ", ".join(t["artists"]),
                "versions": versions,
                "status": (
                    "undecided"
                    if t["id"] not in dec
                    else "accepted" if d is not None else "rejected"
                ),
                "choice": d,
            }
        )
    return out


def version(c: dict, duration: float, res: dict | None) -> dict:
    lines = lrc.parse(c["synced"], duration)
    starts = res["aligned"] if res else [None] * len(lines)
    m = metrics(lines, starts, res["score"]) if res else None
    return {
        "id": c["id"],
        "album": c["album_name"],
        "good": m.frac_within if m else None,
        "lines": [[l.start, l.text, s] for l, s in zip(lines, starts)],
    }


def alignments(data: Path) -> dict[str, dict[int, dict]]:
    path = data / pipeline.ALIGNMENTS
    if not path.exists():
        return {}
    return {
        a["track_id"]: {c["lrclib_id"]: c for c in a["candidates"]}
        for a in pipeline.read(path)
    }


def candidate_ids(data: Path) -> dict[str, set[int]]:
    return {
        r["track"]["id"]: {c["id"] for c in r["candidates"]}
        for r in pipeline.read(data / pipeline.CANDIDATES)
    }


def byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """Parse a single `bytes=a-b` range into inclusive bounds; None means the whole file."""
    m = _RANGE.fullmatch(header or "")
    if not m or not (m.group(1) or m.group(2)):
        return None
    a, b = m.group(1), m.group(2)
    if not a:  # suffix form: the last b bytes
        return max(0, size - int(b)), size - 1
    return int(a), min(int(b), size - 1) if b else size - 1
