"""Command line for the dataset pipeline: tracks → match → record → align → build → push."""

import logging
from pathlib import Path
from typing import Annotated

import typer

from . import pipeline, review
from .verify import Thresholds

app = typer.Typer(no_args_is_help=True, add_completion=False)
Data = Annotated[Path, typer.Option(help="Directory for pipeline JSONL files.")]
Audio = Annotated[Path, typer.Option(help="spt-dl recording cache (<track-id>.flac).")]
DATA, AUDIO = Path("data"), Path(".cache/audio")


@app.callback()
def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")


@app.command()
def tracks(playlist: str, data: Data = DATA) -> None:
    """Fetch a playlist's tracks (URL, URI, or ID) from Spotify's embed page."""
    typer.echo(f"{pipeline.fetch_tracks(playlist, data)} tracks")


@app.command("match")
def match_(
    data: Data = DATA,
    tol: Annotated[
        float, typer.Option(help="Max |Spotify − LRCLIB| duration, seconds.")
    ] = 1.0,
) -> None:
    """Find synced LRCLIB lyrics matching each track's title, artist, and duration."""
    n, total = pipeline.find_candidates(data, tol)
    typer.echo(f"{n}/{total} tracks have candidates")


@app.command()
def record(
    data: Data = DATA,
    audio: Audio = AUDIO,
    retries: int = 1,
    limit: Annotated[int | None, typer.Option(help="Record at most this many.")] = None,
) -> None:
    """Record tracks that have candidates with spt-dl (real time, macOS only)."""
    ok, failed = pipeline.record(data, audio, retries, limit)
    typer.echo(
        f"recorded {ok}, failed {len(failed)}"
        + (f": {' '.join(failed)}" if failed else "")
    )


@app.command()
def align(
    data: Data = DATA,
    audio: Audio = AUDIO,
    device: Annotated[str, typer.Option(help="auto, cpu, mps, or cuda.")] = "auto",
) -> None:
    """Separate vocals and force-align every candidate's lyrics to the recording."""
    n, missing = pipeline.align(data, audio, device)
    typer.echo(f"aligned {n} tracks; {missing} still lack audio")


@app.command()
def build(
    data: Data = DATA,
    line_tol: Annotated[
        float, typer.Option(help="A line is near-exact within this, seconds.")
    ] = Thresholds.line_tol_s,
    min_frac: Annotated[
        float, typer.Option(help="Share of lines that must be near-exact.")
    ] = Thresholds.min_frac,
) -> None:
    """Keep each track's version with the most near-exact lines, if it has enough."""
    kept, total = pipeline.build(data, Thresholds(line_tol, min_frac))
    typer.echo(f"{kept}/{total} aligned tracks verified → {data / pipeline.DATASET}")


@app.command("review")
def review_(data: Data = DATA, audio: Audio = AUDIO) -> None:
    """Write a local HTML player to check LRC timings against the recordings by ear."""
    typer.echo(review.write_player(data, audio, Thresholds()))


@app.command()
def push(
    repo: str,
    data: Data = DATA,
    public: Annotated[
        bool, typer.Option(help="Publish publicly (lyrics are copyrighted).")
    ] = False,
) -> None:
    """Upload the built dataset to the Hugging Face Hub (private by default)."""
    typer.echo(f"pushed {pipeline.push(data, repo, private=not public)} rows to {repo}")
