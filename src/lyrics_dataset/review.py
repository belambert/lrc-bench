"""Write a local HTML player for checking LRC timings against the recordings by ear."""

import json
import os
from pathlib import Path

from . import lrc, pipeline
from .verify import Thresholds, metrics, passes


def write_player(data: Path, audio: Path, th: Thresholds) -> Path:
    """Write data/player.html; it plays the local FLACs, so it never leaves this machine."""
    cands = {r["track"]["id"]: r for r in pipeline.read(data / pipeline.CANDIDATES)}
    tracks = []
    for a in pipeline.read(data / pipeline.ALIGNMENTS):
        c = cands[a["track_id"]]
        t, recs = c["track"], {r["id"]: r for r in c["candidates"]}
        versions = []
        for res in a["candidates"]:
            lines = lrc.parse(recs[res["lrclib_id"]]["synced"], t["duration_ms"] / 1000)
            m = metrics(lines, res["aligned"], res["score"], th.line_tol_s)
            versions.append(
                {
                    "id": res["lrclib_id"],
                    "pass": passes(m, th),
                    "frac": m.frac_within,
                    "median": m.median_abs_s,
                    "lines": [
                        [l.start, l.end, l.text, s]
                        for l, s in zip(lines, res["aligned"])
                    ],
                }
            )
        versions.sort(key=lambda v: (-v["frac"], v["median"]))
        tracks.append(
            {
                "title": t["title"],
                "artist": ", ".join(t["artists"]),
                "src": os.path.relpath(audio / f"{t['id']}.flac", data),
                "versions": versions,
            }
        )

    out = data / "player.html"
    out.write_text(
        PAGE.replace("__DATA__", json.dumps({"tol": th.line_tol_s, "tracks": tracks}))
    )
    return out


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lyrics Timing Check</title>
<style>
:root { --bg:#fafaf9; --fg:#1c1917; --muted:#78716c; --line:#e7e5e4; --card:#fff;
  --now:#dbeafe; --nowfg:#1e3a8a; --heard:#f59e0b; --ok:#15803d; --bad:#b91c1c; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg:#1c1917; --fg:#f5f5f4; --muted:#a8a29e; --line:#44403c; --card:#292524;
  --now:#1e3a8a; --nowfg:#dbeafe; --heard:#fbbf24; --ok:#4ade80; --bad:#f87171; } }
* { box-sizing:border-box }
body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.45 system-ui, sans-serif }
header { position:sticky; top:0; background:var(--bg); border-bottom:1px solid var(--line);
  padding:12px 16px; z-index:1 }
.row { display:flex; gap:8px; flex-wrap:wrap; align-items:center; max-width:820px; margin:0 auto }
select { font:inherit; padding:6px 8px; border-radius:8px; border:1px solid var(--line);
  background:var(--card); color:var(--fg); max-width:100% }
audio { width:100%; max-width:820px; display:block; margin:10px auto 0 }
.help { max-width:820px; margin:8px auto 0; color:var(--muted); font-size:13px }
.help b { color:var(--fg) }
.swatch { display:inline-block; width:10px; height:10px; border-radius:2px; vertical-align:-1px }
main { max-width:820px; margin:0 auto; padding:8px 16px 40vh }
.l { display:grid; grid-template-columns:4.5em 1fr auto; gap:10px; padding:6px 8px;
  border-radius:8px; border-left:4px solid transparent; cursor:pointer }
.l:hover { background:var(--card) }
.t { color:var(--muted); font-variant-numeric:tabular-nums }
.off { font-variant-numeric:tabular-nums; font-size:13px }
.ok { color:var(--ok) } .bad { color:var(--bad) } .na { color:var(--muted) }
.now { background:var(--now); color:var(--nowfg) }
.now .t { color:inherit }
.heard { border-left-color:var(--heard) }
.verdict { font-weight:600 }
</style></head><body>
<header>
  <div class="row">
    <select id="track"></select>
    <select id="version"></select>
    <span id="verdict" class="verdict"></span>
  </div>
  <audio id="audio" controls preload="auto"></audio>
  <p class="help"><span class="swatch" style="background:var(--now)"></span> <b>Highlighted</b>
    = the line the lyrics file says is being sung now.
    <span class="swatch" style="background:var(--heard)"></span> <b>Orange bar</b> = the line the
    aligner heard. If the highlight moves in step with the singing, the file's timing is good.
    Click a line to jump to just before it.</p>
</header>
<main id="lines"></main>
<script>
const D = __DATA__;
const $ = id => document.getElementById(id);
const audio = $("audio");
let lines = [], rows = [];

const fmt = s => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, "0")}`;
const at = (t, starts) => { let i = -1; starts.forEach((s, k) => { if (s !== null && s <= t) i = k; }); return i; };

D.tracks.forEach((t, i) => $("track").add(new Option(`${t.title} — ${t.artist}`, i)));

function loadTrack() {
  const t = D.tracks[$("track").value];
  $("version").innerHTML = "";
  t.versions.forEach((v, i) => $("version").add(new Option(
    `version ${i + 1}: ${Math.round(v.frac * 100)}% on time, median ${v.median.toFixed(2)}s`, i)));
  audio.src = t.src;
  loadVersion();
}

function loadVersion() {
  const v = D.tracks[$("track").value].versions[$("version").value];
  lines = v.lines;
  $("verdict").textContent = v.pass ? "passes" : "fails";
  $("verdict").className = "verdict " + (v.pass ? "ok" : "bad");
  $("lines").innerHTML = "";
  rows = lines.map(([start, , text, heard]) => {
    const el = document.createElement("div");
    const off = heard === null ? null : heard - start;
    const cls = off === null ? "na" : Math.abs(off) <= D.tol ? "ok" : "bad";
    el.className = "l";
    el.innerHTML = `<span class="t">${fmt(start)}</span><span></span>
      <span class="off ${cls}">${off === null ? "not heard" : (off >= 0 ? "+" : "") + off.toFixed(2) + "s"}</span>`;
    el.children[1].textContent = text;
    el.onclick = () => { audio.currentTime = Math.max(0, start - 1); audio.play(); };
    $("lines").append(el);
    return el;
  });
  tick();
}

let lastNow = -1;
function tick() {
  const t = audio.currentTime;
  const now = at(t, lines.map(l => l[0]));
  const heard = at(t, lines.map(l => l[3]));
  rows.forEach((el, i) => { el.classList.toggle("now", i === now); el.classList.toggle("heard", i === heard); });
  if (now !== lastNow && now >= 0 && !audio.paused) rows[now].scrollIntoView({ block: "center", behavior: "smooth" });
  lastNow = now;
}

$("track").onchange = loadTrack;
$("version").onchange = loadVersion;
audio.ontimeupdate = tick;
(function loop() { if (!audio.paused) tick(); requestAnimationFrame(loop); })();
loadTrack();
</script></body></html>
"""
