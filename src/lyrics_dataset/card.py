"""Render the Hub dataset card from the built rows, so its numbers never go stale."""

import statistics
from importlib.resources import files
from string import Template

from .verify import GOOD


def render(rows: list[dict], reviewed: int, aligned: dict[str, dict[int, dict]]) -> str:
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
    page = files(__package__).joinpath("dataset_card.md").read_text()
    return Template(page).substitute(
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
