"""Command line: tracks → match → record → align → review → build → separate → push."""

import logging
from pathlib import Path
from typing import Annotated

import typer

from . import dataset, pipeline, review
from .align import SEPARATORS
from .store import DATASET

app = typer.Typer(no_args_is_help=True, add_completion=False)
Data = Annotated[Path, typer.Option(help="Directory for pipeline JSONL files.")]
Audio = Annotated[Path, typer.Option(help="spt-dl recording cache (<track-id>.flac).")]
Device = Annotated[str, typer.Option(help="auto, cpu, mps, or cuda.")]
DATA, AUDIO, VOCALS = Path("data"), Path(".cache/audio"), Path(".cache/vocals")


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
    device: Device = "auto",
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
def separate(
    model: Annotated[str, typer.Argument(help="htdemucs or htdemucs_ft.")],
    data: Annotated[Path, typer.Option(help="Where build wrote dataset.jsonl.")] = DATA,
    audio: Audio = AUDIO,
    vocals: Annotated[
        Path, typer.Option(help="Stem cache; stems go to <vocals>/<model>/.")
    ] = VOCALS,
    device: Device = "auto",
) -> None:
    """Separate the vocals of every dataset track with a Demucs model, for push --vocals."""
    check_model(model)
    n = pipeline.separate(data, audio, vocals / model, model, device)
    typer.echo(f"separated {n} tracks → {vocals / model}")


@app.command()
def build(
    data: Annotated[
        Path, typer.Option(help="Root holding playlist directories, or one of them.")
    ] = DATA,
) -> None:
    """Combine every playlist's accepted LRCLIB versions into dataset.jsonl and its card."""
    kept, total = dataset.build(data)
    typer.echo(f"{kept} accepted of {total} reviewed → {data / DATASET}")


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
    vocals: Annotated[
        str | None,
        typer.Option(
            help="Embed this Demucs model's vocals stems instead (implies --with-audio)."
        ),
    ] = None,
    audio: Audio = AUDIO,
    stems: Annotated[
        Path, typer.Option(help="Stem cache written by separate.")
    ] = VOCALS,
) -> None:
    """Upload the combined dataset and its card to the Hub, replacing them (private by default)."""
    if vocals:
        check_model(vocals)
        with_audio, audio = True, stems / vocals
    if with_audio and public:
        raise typer.BadParameter("refusing to publish copyrighted recordings publicly")
    n = dataset.push(
        data,
        repo,
        private=not public,
        audio=audio if with_audio else None,
        variant=vocals or ("mix" if with_audio else None),
    )
    what = f" with {vocals} vocals" if vocals else " with audio" if with_audio else ""
    typer.echo(f"pushed {n} rows{what} to {repo}")


def check_model(model: str) -> None:
    if model not in SEPARATORS:
        raise typer.BadParameter(f"choose one of {', '.join(SEPARATORS)}")
