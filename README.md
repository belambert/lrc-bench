# lyrics-dataset

Builds a Hugging Face dataset that pairs Spotify track IDs with LRCLIB synced
lyrics whose line timings have been checked against the actual Spotify audio.

    Spotify playlist ──► tracks ──► LRCLIB candidates ──► spt-dl recording
                                                               │
                         dataset ◄── build ◄── forced alignment (vocals only)

## How It Works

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
4. **align**: separates vocals with Demucs (`htdemucs`), then force-aligns
   each candidate's lyric text with torchaudio's multilingual MMS aligner
   (text romanized with uroman). The aligner sees only the words, never the LRC
   timestamps, so its line starts are an independent measurement. Results go to
   `alignments.jsonl` and the step resumes where it left off.
5. **build**: compares each line's LRC start with its aligned start, picks the
   version with the most near-exact lines, and keeps the track if that version
   passes the threshold below. It runs on the stored alignments, so you can
   tune thresholds without re-aligning.
6. **push**: uploads `dataset.jsonl` to the Hub as a private dataset by
   default.

| Threshold    | Default | Meaning                                    |
|--------------|---------|--------------------------------------------|
| `--line-tol` | 0.2s    | A line is near-exact within this offset    |
| `--min-frac` | 0.5     | Share of all lines that must be near-exact |

Lines far off are ignored rather than penalized: the aligner loses its place
in sparse or held vocals, so a correct LRC can still have a run of lines
seconds off. An LRC with genuinely shifted timing has few near-exact lines
anywhere, so it still fails.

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

    uv run lyrics-dataset tracks "https://open.spotify.com/playlist/<id>"
    uv run lyrics-dataset match
    uv run lyrics-dataset record
    uv run lyrics-dataset align
    uv run lyrics-dataset build
    uv run lyrics-dataset push <user>/<dataset>

Intermediate files go to `data/` (`--data`) and recordings to `.cache/audio/`
(`--audio`, spt-dl's `<track-id>.flac` cache). Every stage takes `--help`.
Give each playlist its own `--data` directory, such as
`data/<playlist-id>`, because `tracks` overwrites that directory's track
list. All playlists share the recording cache.

To check timings by ear before choosing thresholds:

    uv run lyrics-dataset review
    open data/player.html

The player highlights the line the LRC says is being sung and marks the line
the aligner heard. It plays the local recordings, so nothing leaves the
machine. Don't use it while `record` runs: the output is routed to the
loopback, so you won't hear it, and its sound would leak into the capture.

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
| `lines`               | list         | `start`, `end`, `text`, `aligned_start`       |
| `frac_within`         | float        | Share of lines within `--line-tol`            |
| `median_abs_offset_s` | float        | Median absolute line offset                   |
| `median_offset_s`     | float        | Median signed offset; positive: LRC is early  |
| `align_score`         | float        | Mean aligner token probability                |

## Caveats

- Lyrics are copyrighted, which is why `push` creates a private dataset unless
  you pass `--public`. Recordings stay local and are never uploaded.
- Recording your own stream violates Spotify's Terms of Service (see spt-dl).
- Some LRCLIB entries for a track share timings to the hundredth of a second,
  differing only in case or punctuation, so they are likely copies and share
  any timing error. A track with several candidates can still have none that
  pass.

## Development

    uv run pytest
    uvx black .
    uvx isort .

CI runs lint and the tests on pushes to `main` and on pull requests. The tests
install the package without extras, because the private spt-dl git dependency
isn't reachable from CI.
