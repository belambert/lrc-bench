"""Filter LRCLIB records down to strict matches for a Spotify track."""

import re
import unicodedata

from .lrclib import Record
from .spotify import Track

_FEAT = re.compile(r"\b(feat|ft|featuring)\b\.?.*$")  # "with" is too common in titles
_BRACKETS = re.compile(r"[\(\[].*?[\)\]]")
# "Song - Remastered 2011", "Song - Radio Edit"
_DASH_SUFFIX = re.compile(r"\s+-\s+.*$")
_NON_ALNUM = re.compile(r"[^\w]+")


def candidates(t: Track, recs: list[Record], tol_s: float = 1.0) -> list[Record]:
    """Synced, non-instrumental records matching title, artist, and duration within tol_s."""
    dur = t.duration_ms / 1000
    out, seen = [], set()
    for r in sorted(recs, key=lambda r: abs(r.duration - dur)):
        ok = (
            r.synced
            and not r.instrumental
            and abs(r.duration - dur) <= tol_s
            and norm_title(r.track_name) == norm_title(t.title)
            and artist_ok(t.artists, r.artist_name)
        )
        if ok and r.synced not in seen:
            seen.add(r.synced)
            out.append(r)
    return out


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return _NON_ALNUM.sub(" ", s).strip()


def norm_title(s: str) -> str:
    s = _DASH_SUFFIX.sub("", _BRACKETS.sub("", s.casefold()))
    return norm(_FEAT.sub("", s))


def artist_ok(artists: list[str], lrclib_artist: str) -> bool:
    """Any Spotify artist appears as whole words in LRCLIB's artist string."""
    hay = f" {norm(lrclib_artist)} "
    return any(f" {norm(a)} " in hay for a in artists if norm(a))
