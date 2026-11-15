# lrc-bench

A tool for manually verifying LRCLIB synced lyrics against the actual Spotify
audio. You listen to each recording with its LRCLIB timings, accept the right
version or reject them all, and the accepted pairs of Spotify track ID and LRC
become LRC-Bench, a lyrics-to-audio alignment benchmark on the Hugging Face
Hub.

## Datasets

All four are private and hold the same 55 tracks and timings; they differ only
in the audio.

| Dataset                                                                                                        | Audio                                         |
|----------------------------------------------------------------------------------------------------------------|-----------------------------------------------|
| [blambert/lrc-bench](https://huggingface.co/datasets/blambert/lrc-bench)                                       | None; timings refer to the Spotify track      |
| [blambert/lrc-bench-audio](https://huggingface.co/datasets/blambert/lrc-bench-audio)                           | The Spotify recording, 48 kHz stereo FLAC     |
| [blambert/lrc-bench-vocals-htdemucs](https://huggingface.co/datasets/blambert/lrc-bench-vocals-htdemucs)       | Vocals stem from `htdemucs`, 44.1 kHz FLAC    |
| [blambert/lrc-bench-vocals-htdemucs-ft](https://huggingface.co/datasets/blambert/lrc-bench-vocals-htdemucs-ft) | Vocals stem from `htdemucs_ft`, 44.1 kHz FLAC |

## How It Works

    Spotify playlist ──► tracks ──► LRCLIB candidates ──► spt-dl recording
                                                               │
          dataset ◄── build ◄── review by ear ◄── forced alignment (a hint)
             │
             └──► separate (Demucs vocals) ──► push, with or without audio

1. **tracks**: reads the playlist from Spotify's public embed page (no API
   keys). This gives each track's ID, title, artists, and exact duration in ms.
   The embed page lists at most about 100 tracks.
2. **match**: searches LRCLIB and keeps synced, non-instrumental records whose
   normalized title and artist match and whose duration is within 1.0s of
   Spotify's. LRCLIB stores whole seconds, so a tighter limit rejects correct
   matches on rounding alone. Records with identical lyrics are merged. It
   backs off when LRCLIB rate-limits and resumes a partial run; delete
   `candidates.jsonl` to redo it, e.g. after changing `--tol`. Across the 142
   tracks checked so far, from a pop playlist and a French one, 16% had no
   match, 38% had one, and 46% had two or more, with at most 6 versions for
   one track.
3. **record**: records each track that has a candidate with
   [spt-dl](https://github.com/belambert/spt-dl). It runs in real time on
   macOS and takes over the audio output while it plays.
4. **align** (optional): separates vocals with Demucs (`htdemucs`), then
   force-aligns each candidate's lyric text with torchaudio's multilingual MMS
   aligner (text romanized with uroman). The aligner sees only the words, never
   the LRC timestamps, so its line starts are an independent hint. It is not a
   verdict: it loses its place in sparse or held vocals, so correct LRCs often
   have runs of lines far off. Results go to `alignments.jsonl`, and the step
   resumes where it left off.
5. **review**: a local page for listening to each recording with its LRCLIB
   timings. A track with one version gets **Good** or **Not good**; a track
   with several gets **Use this version** or **None are good**, and versions
   can be marked **Not good** along the way to narrow the choice. Decisions are
   appended to `decisions.jsonl` and marks to `marks.jsonl`; in both, the
   latest entry wins. Marks don't affect the dataset.
6. **build**: combines every playlist's accepted versions under `data/` into
   `data/dataset.jsonl`. A track reviewed in several playlists keeps its most
   recent decision. It also renders the dataset card, `data/README.md`, from
   the template in `src/lrc_bench/templates/dataset_card.md`, filling in the counts
   and the MMS baseline score so they always match the data, plus a variant
   for each kind of embedded audio.
7. **separate** (optional): extracts the vocals stem of every dataset track
   with a Demucs model, `htdemucs` or `htdemucs_ft` (a fine-tuned bag of four,
   of which only the vocals model runs), into
   `.cache/vocals/<model>/<track-id>.flac` as 16-bit, 44.1 kHz stereo. The
   stems keep the recording's length and start, so the timings apply
   unchanged. It skips stems that already exist.
8. **push**: uploads `data/dataset.jsonl` and the card to the Hub, replacing
   what's there, as a private dataset by default. With `--with-audio` it also
   embeds each track's recording, and with `--vocals <model>` that model's
   vocals stems instead; each uses its own card variant
   (`data/README.mix.md`, `data/README.<model>.md`). It refuses to combine
   either with `--public`.

## Setup

    brew install --cask blackhole-2ch    # spt-dl's prerequisites; see its README
    brew install ffmpeg switchaudio-osx
    uv sync --all-extras

The extras split the work by machine: `record` (spt-dl, macOS only), `verify`
(torch, Demucs, MMS; cpu, mps, or cuda), and `hub` (datasets). On a Linux GPU
box that reads a synced audio cache, `uv sync --extra verify --extra hub` is
enough. The first `align` run downloads about 1.3 GB of model weights.

Log in to the Hub before pushing:

    uvx hf auth login

## Usage

    uv run lrc-bench tracks "https://open.spotify.com/playlist/<id>"
    uv run lrc-bench match
    uv run lrc-bench record
    uv run lrc-bench align
    uv run lrc-bench review
    uv run lrc-bench build
    uv run lrc-bench push blambert/lrc-bench
    uv run lrc-bench push blambert/lrc-bench-audio --with-audio
    uv run lrc-bench separate htdemucs
    uv run lrc-bench push blambert/lrc-bench-vocals-htdemucs --vocals htdemucs
    uv run lrc-bench separate htdemucs_ft
    uv run lrc-bench push blambert/lrc-bench-vocals-htdemucs-ft --vocals htdemucs_ft

`build`, `separate`, and `push` work on all playlists at once; the other stages take one
playlist's directory with `--data data/<playlist-id>`.

Intermediate files go to `data/` (`--data`), recordings to `.cache/audio/`
(`--audio`, spt-dl's `<track-id>.flac` cache), and vocals stems to
`.cache/vocals/`. Every stage takes `--help`.
Give each playlist its own `--data` directory, such as
`data/<playlist-id>`, because `tracks` overwrites that directory's track
list. All playlists share the recording cache.

Each playlist's `decisions.jsonl` and `marks.jsonl` are committed to git: they
are the only hand-made state and hold only IDs. Everything else under `data/`
is ignored, since it can be regenerated and the candidate and dataset files
contain copyrighted lyrics. To rebuild a reviewed playlist elsewhere, run
`tracks` and `match` for it, then `build`.

## Reviewing

`review` starts a server on `127.0.0.1:8765` and opens it in the browser. It
plays the recordings from the local cache and saves decisions to the data
directory, so nothing leaves the machine. Any recorded track with candidates
can be reviewed, aligned or not; reload the page to pick up new recordings.

- The blue highlight follows the line the LRC says is being sung. If it changes
  as each line starts, the timing is good.
- The yellow bar marks the line the aligner heard, and each line shows its
  offset from the aligned start. The window is lopsided, since a line shown
  a little early reads fine but one shown late reads wrong: green is up to
  0.5s early or 0.1s late (the aligner's own jitter), orange is earlier than
  that, and red is later. Versions are ordered by their share of green lines.
- Each version shows how its timings differ from the version shown: lines are
  paired by text, ignoring case and punctuation, and it lists the median
  start-time difference and how many lines pair up. Near-copies read as
  "same timings as shown" or a Δ of a few hundredths of a second.
- Switching versions keeps the audio playing, so you can compare them on the
  same passage. Marking a version not good dims it and moves to the next one
  still in the running; a marked version can't be accepted until unmarked, and
  the accepted version can't be marked. After a decision the page moves to the next unreviewed track,
  starting just before its first line.

| Key                | Action                                  |
|--------------------|-----------------------------------------|
| `Space`            | Play or pause                           |
| `1`–`9`            | Show that version                       |
| `Enter`            | Accept the shown version (Good)         |
| `X`                | Reject (Not good / None are good)       |
| `B`                | Mark or unmark the shown version        |
| `N`, `P`           | Next or previous track                  |
| `←`, `→`           | Back or forward 5 seconds               |

`/#<spotify-track-id>` opens straight to a track. Don't review while `record`
runs: the output is routed to the loopback, so you won't hear it, and its
sound would leak into the capture.

## Dataset Schema

| Column                | Type         | Notes                                         |
|-----------------------|--------------|-----------------------------------------------|
| `spotify_track_id`    | string       | 22-char Spotify ID                            |
| `title`, `artists`    | string, list | From Spotify                                  |
| `duration_ms`         | int          | Spotify duration                              |
| `lrclib_id`           | int          | LRCLIB record ID                              |
| `lrclib_*_name`       | string       | Track, artist, and album as listed on LRCLIB  |
| `lrclib_duration_s`   | float        | LRCLIB duration                               |
| `synced_lyrics`       | string       | Raw LRC                                       |
| `lines`               | list         | `start`, `end`, `text`                        |

## Caveats

- Lyrics are copyrighted, which is why `push` creates a private dataset unless
  you pass `--public`. Recordings and stems are only uploaded with
  `--with-audio` or `--vocals`, which always keep the dataset private; don't
  share access to them.
- Recording your own stream violates Spotify's Terms of Service (see spt-dl).
- Some LRCLIB entries for a track share timings to the hundredth of a second,
  differing only in case or punctuation, so they are likely copies and share
  any timing error. A track with several candidates can still have none that
  are good.

## Development

    uv run pytest
    uvx black .
    uvx isort .

CI runs lint and the tests on pushes to `main` and on pull requests. The tests
install the package without extras, because the private spt-dl git dependency
isn't reachable from CI.

The package in `src/lrc_bench/` is laid out by job:

```
cli.py        commands; each calls into one module below
spotify.py    playlist and track metadata from Spotify's embed page
lrclib.py     LRCLIB search client
match.py      which LRCLIB records match a Spotify track
lrc.py        LRC parsing
store.py      a playlist's data directory: JSONL files and readers
decisions.py  review decisions and marks (append-only logs)
pipeline.py   collection stages: tracks, match, record, align, separate
align.py      Demucs separation and MMS forced alignment (needs torch)
metrics.py    scores aligned starts against the LRC's timings
review.py     the local review server
dataset.py    build the dataset and push it to the Hub
card.py       render the dataset card
templates/    player.html and dataset_card.md
```
