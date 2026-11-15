"""Render the Hub dataset card from the built rows, so its numbers never go stale."""

import statistics
from importlib.resources import files
from string import Template

from .align import SEPARATORS
from .metrics import GOOD

# card variants by what the `audio` column holds: None (no audio), the mix, or a
# Demucs model's vocals stem
VARIANTS = (None, "mix", *SEPARATORS)

NO_AUDIO = """Audio is not included. Timings refer to the Spotify recording identified by
`spotify_track_id`, measured from its start. Other releases of the same song,
such as remasters or radio edits, can be offset or edited differently."""

LOADING = """Decoding needs an audio backend for `datasets` (`torchcodec`); load with
`.cast_column("audio", Audio(decode=False))` to get the raw FLAC bytes."""

MIX = f"""The `audio` column holds each track's recording: 48 kHz stereo FLAC captured
from the Spotify desktop app, cut to start exactly at the track's 0:00, so the
timings are measured from the first sample. The recordings are copyrighted and
were made for private research use; do not redistribute them.

{LOADING}"""

VOCALS = Template(
    f"""The `audio` column holds the vocals stem of each track's recording, separated
with Demucs `$model`. $about

The recordings are 48 kHz stereo captures from the Spotify desktop app, cut to
start exactly at the track's 0:00. The stems are 16-bit, 44.1 kHz stereo FLAC
(Demucs's native rate), the same length and starting at the same instant, so
the timings apply unchanged. Separation leaves some bleed from other instruments and can
thin out quiet, whispered, or heavily processed vocals. The recordings and
stems are copyrighted and were made for private research use; do not
redistribute them.

{LOADING}"""
)

ABOUT = {
    "htdemucs": """`htdemucs` is Hybrid Transformer Demucs v4, the same model
the MMS baseline separates vocals with.""",
    "htdemucs_ft": """`htdemucs_ft` is Hybrid Transformer Demucs v4 fine-tuned
per source, a bag of four models; only its vocals model was run, which gives
the bag's vocals output. It usually separates a little more cleanly than
`htdemucs`.""",
}

FIELD = "| `audio`              | audio        | {:<46} |\n"


def render(
    rows: list[dict],
    reviewed: int,
    aligned: dict[str, dict[int, dict]],
    audio: str | None = None,
) -> str:
    """Fill the card template; `aligned` maps track ID to LRCLIB ID to alignment."""
    offs, n_lines = [], 0
    for r in rows:
        n_lines += len(r["lines"])
        res = aligned.get(r["spotify_track_id"], {}).get(r["lrclib_id"])
        if res:
            offs += [
                a - l["start"]
                for l, a in zip(r["lines"], res["aligned"])
                if a is not None
            ]
    abs_offs = [abs(o) for o in offs] or [float("nan")]

    pct = lambda x: f"{x:.1%}" if n_lines else "n/a"
    page = files(__package__).joinpath("templates/dataset_card.md").read_text()
    return Template(page).substitute(
        **audio_parts(audio),
        tracks=len(rows),
        lines=n_lines,
        hours=f"{sum(r['duration_ms'] for r in rows) / 3.6e6:.1f}",
        reviewed=reviewed,
        rejected=reviewed - len(rows),
        early_s=GOOD.early_s,
        late_s=GOOD.late_s,
        baseline_good=pct(sum(GOOD.ok(o) for o in offs) / max(n_lines, 1)),
        baseline_coverage=pct(len(offs) / max(n_lines, 1)),
        baseline_median=f"{statistics.median(abs_offs):.2f}",
        baseline_mae=f"{statistics.mean(abs_offs):.2f}",
    )


def audio_parts(audio: str | None) -> dict[str, str]:
    """The template fields that depend on the card variant."""
    if audio is None:
        return dict(
            pretty_name="LRC-Bench",
            audio_tags="",
            audio_field="",
            audio_section=NO_AUDIO,
        )
    if audio == "mix":
        name, note, section = (
            "LRC-Bench Audio",
            "48 kHz stereo FLAC of the Spotify recording",
            MIX,
        )
    else:
        name = f"LRC-Bench Vocals ({audio})"
        note = f"Vocals stem ({audio}), 44.1 kHz FLAC"
        section = VOCALS.substitute(model=audio, about=ABOUT[audio])
    return dict(
        pretty_name=name,
        audio_tags="- audio",
        audio_field=FIELD.format(note),
        audio_section=section,
    )
