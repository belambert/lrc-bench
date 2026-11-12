"""Command line for the pipeline: tracks → match → record → align → review → build → push."""

import logging
from pathlib import Path
from typing import Annotated

import typer

from . import pipeline, review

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
    """Force-align every candidate's lyrics to its recording, as a hint for review."""
    n, missing = pipeline.align(data, audio, device)
    typer.echo(f"aligned {n} tracks; {missing} still lack audio")


@app.command("review")
def review_(
    data: Data = DATA,
    audio: Audio = AUDIO,
    port: int = 8765,
    open_browser: Annotated[bool, typer.Option("--open/--no-open")] = True,
) -> None:
    """Listen to each recording and accept or reject its LRCLIB timings (local server)."""
    review.serve(data, audio, port, open_browser)


@app.command()
def build(
    data: Annotated[
        Path, typer.Option(help="Root holding playlist directories, or one of them.")
    ] = DATA,
) -> None:
    """Combine every playlist's accepted LRCLIB versions into dataset.jsonl and its card."""
    kept, total = pipeline.build(data)
    typer.echo(f"{kept} accepted of {total} reviewed → {data / pipeline.DATASET}")


@app.command()
def push(
    repo: str,
    data: Annotated[Path, typer.Option(help="Where build wrote dataset.jsonl.")] = DATA,
    public: Annotated[
        bool, typer.Option(help="Publish publicly (lyrics are copyrighted).")
    ] = False,
    with_audio: Annotated[
        bool,
        typer.Option(help="Embed each track's recording (copyrighted; keep private)."),
    ] = False,
    audio: Audio = AUDIO,
) -> None:
    """Upload the combined dataset and its card to the Hub, replacing them (private by default)."""
    if with_audio and public:
        raise typer.BadParameter("refusing to publish copyrighted recordings publicly")
    n = pipeline.push(
        data, repo, private=not public, audio=audio if with_audio else None
    )
    typer.echo(f"pushed {n} rows{' with audio' if with_audio else ''} to {repo}")
