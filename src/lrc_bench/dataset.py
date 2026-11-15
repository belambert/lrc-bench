"""Build the dataset from reviewed playlists and push it, with its card, to the Hub."""

from pathlib import Path

from . import card, decisions, lrc
from .lrclib import Record
from .spotify import Track
from .store import CANDIDATES, DATASET, alignments, playlists, read, write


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


def card_path(data: Path, variant: str | None = None) -> Path:
    """Where build writes a card variant: README.md, or README.<variant>.md."""
    return data / (f"README.{variant}.md" if variant else "README.md")
