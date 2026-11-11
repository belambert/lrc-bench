"""Track metadata from Spotify's public embed pages (no API credentials)."""

import json
import re
import urllib.request
from dataclasses import dataclass

EMBED = "https://open.spotify.com/embed/{kind}/{id}"
UA = "lyrics-dataset/0.1"
_REF = re.compile(
    r"(?:spotify:|open\.spotify\.com/(?:intl-\w+/)?)?(track|playlist)?[:/]?([A-Za-z0-9]{22})"
)
_NEXT = re.compile(
    r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.S
)


@dataclass
class Track:
    id: str
    title: str
    artists: list[str]
    duration_ms: int


def playlist_tracks(ref: str) -> list[Track]:
    """Return a playlist's playable tracks; the embed page lists at most ~100."""
    ent = entity("playlist", parse_ref(ref, "playlist"))
    # playlists can list a track twice; keep the first
    ids = playlist_ids(ent)
    # the playlist's artist subtitle is a joined string; track pages list artists
    return [track(tid) for tid in ids]


def playlist_ids(ent: dict) -> list[str]:
    """Playable track IDs in playlist order, without repeats."""
    ids = (
        t["uri"].rsplit(":", 1)[1]
        for t in ent["trackList"]
        if t.get("entityType") == "track" and t.get("isPlayable")
    )
    return list(dict.fromkeys(ids))


def track(tid: str) -> Track:
    return parse_track(entity("track", tid))


def parse_ref(ref: str, kind: str) -> str:
    """Extract the 22-char ID from a URL, URI, or bare ID of the given kind."""
    m = _REF.search(ref)
    if not m or (m.group(1) and m.group(1) != kind):
        raise ValueError(f"not a Spotify {kind} reference: {ref!r}")
    return m.group(2)


def parse_track(ent: dict) -> Track:
    return Track(
        id=ent["id"],
        title=ent["title"],
        artists=[a["name"] for a in ent["artists"]],
        duration_ms=int(ent["duration"]),
    )


def entity(kind: str, id: str) -> dict:
    req = urllib.request.Request(
        EMBED.format(kind=kind, id=id), headers={"User-Agent": UA}
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        html = resp.read().decode()
    m = _NEXT.search(html)
    if not m:
        raise RuntimeError(f"no embed data for {kind} {id}")
    return json.loads(m.group(1))["props"]["pageProps"]["state"]["data"]["entity"]
