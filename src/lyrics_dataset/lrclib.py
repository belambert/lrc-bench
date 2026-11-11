"""Minimal LRCLIB (lrclib.net) search client."""

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

API = "https://lrclib.net/api"
UA = "lyrics-dataset/0.1"


@dataclass
class Record:
    id: int
    track_name: str
    artist_name: str
    album_name: str
    duration: float  # whole seconds in practice
    instrumental: bool
    synced: str | None


def search(track: str, artist: str, tries: int = 6) -> list[Record]:
    """Search by title and artist, backing off when LRCLIB rate-limits or hiccups."""
    q = urllib.parse.urlencode({"track_name": track, "artist_name": artist})
    req = urllib.request.Request(f"{API}/search?{q}", headers={"User-Agent": UA})
    for n in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return [parse(r) for r in json.load(resp)]
        except urllib.error.HTTPError as e:
            if (e.code != 429 and e.code < 500) or n == tries - 1:
                raise
            time.sleep(retry_after(e.headers.get("Retry-After"), n))
    raise AssertionError("unreachable")


def retry_after(header: str | None, attempt: int) -> float:
    """Seconds to wait: the server's Retry-After if numeric, else 5, 10, 20, ... capped."""
    if header and header.strip().isdigit():
        return float(header)
    return min(5.0 * 2**attempt, 120.0)


def parse(r: dict) -> Record:
    return Record(
        id=r["id"],
        track_name=r["trackName"] or "",
        artist_name=r["artistName"] or "",
        album_name=r["albumName"] or "",
        duration=float(r["duration"] or 0),
        instrumental=bool(r["instrumental"]),
        synced=r["syncedLyrics"] or None,
    )
