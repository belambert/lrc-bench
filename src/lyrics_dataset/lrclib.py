"""Minimal LRCLIB (lrclib.net) search client."""

import json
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


def search(track: str, artist: str) -> list[Record]:
    q = urllib.parse.urlencode({"track_name": track, "artist_name": artist})
    req = urllib.request.Request(f"{API}/search?{q}", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return [parse(r) for r in json.load(resp)]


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
