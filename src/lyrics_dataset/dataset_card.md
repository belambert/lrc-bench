---
pretty_name: LRC-Bench
license: other
language:
- en
- fr
- es
size_categories:
- n<1K
tags:
- lyrics
- lyrics-alignment
- lrc
- music
configs:
- config_name: default
  data_files:
  - split: train
    path: data/train-*
---

# LRC-Bench

LRC-Bench is a set of line-level synced lyrics (LRC) for Spotify tracks whose
timings were checked by ear against the actual Spotify recording. Each track's
candidate timings come from [LRCLIB](https://lrclib.net); a person listened to
the recording with each candidate and either accepted the best one or rejected
them all. Only accepted timings are included.

It is meant as a benchmark for lyrics-to-audio alignment: given a recording and
its lyric lines, predict when each line starts.

| | |
|---|---|
| Tracks | $tracks |
| Lyric lines | $lines |
| Audio duration | $hours h |
| Tracks reviewed | $reviewed ($rejected rejected because no candidate was good) |
| Languages | Mostly French and English, some Spanish |

## Task and Scoring

For each line, a system predicts a start time in seconds from the start of the
Spotify recording. Let *d* = predicted start − reference start.

- **Primary metric:** the share of all reference lines with
  −$late_s s ≤ *d* ≤ +$early_s s. Lines a system doesn't predict count as misses.
- **Secondary:** the median and mean of |*d*| over predicted lines.

The window is lopsided on purpose. The references are display times a listener
accepted, and a line shown slightly before it's sung reads fine while one shown
late reads wrong, so the accepted timestamps tend to sit a little ahead of the
sung onset. A prediction a few tenths of a second after the reference is
expected; one before it is not.

## Baseline

The MMS forced aligner (`torchaudio.pipelines.MMS_FA`, lyrics romanized with
uroman) run on vocals separated with Demucs `htdemucs`:

| Metric | MMS baseline |
|---|---|
| Lines in window | $baseline_good |
| Lines predicted | $baseline_coverage |
| Median \|*d*\| | $baseline_median s |
| Mean \|*d*\| | $baseline_mae s |

The mean is much larger than the median because the aligner sometimes loses
its place in sparse or held vocals and is several seconds off for a run of
lines.

This baseline is optimistic. Its alignments were shown to the annotator as a
hint during review, and candidates were ordered by agreement with it, so the
accepted set may favor timings it already agrees with.

## Data Fields

| Column               | Type         | Notes                                          |
|----------------------|--------------|------------------------------------------------|
| `spotify_track_id`   | string       | 22-character Spotify track ID                  |
| `title`, `artists`   | string, list | From Spotify                                   |
| `duration_ms`        | int          | Spotify duration                               |
| `lrclib_id`          | int          | The accepted LRCLIB record                     |
| `lrclib_*_name`      | string       | Track, artist, and album as listed on LRCLIB   |
| `lrclib_duration_s`  | float        | LRCLIB duration (whole seconds)                |
| `synced_lyrics`      | string       | The accepted LRC, as published on LRCLIB       |
| `lines`              | list         | Parsed lines: `start`, `end` (seconds), `text` |

A line's `end` is the next line's start, or the start of a blank LRC line that
marks an instrumental gap.

## How It Was Made

1. Tracks came from Spotify playlists.
2. LRCLIB was searched by title and artist. Candidates were kept only if they
   had synced lyrics, matched the normalized title and artist, and were within
   1 second of Spotify's duration. Candidates with identical lyrics were merged.
3. Each track was recorded from the Spotify desktop app, starting exactly at
   the track's 0:00.
4. One person listened to each recording with every candidate's timings
   highlighted in time, and accepted one or rejected all.

## Audio

Audio is not included. Timings refer to the Spotify recording identified by
`spotify_track_id`, measured from its start. Other releases of the same song,
such as remasters or radio edits, can be offset or edited differently.

## Limitations

- Small, and drawn from two playlists: current pop and French chanson.
- One annotator, so there is no measure of agreement between annotators.
- Line-level timing only; no word timings.
- Some LRCLIB candidates are near-copies of each other, so a track whose
  copies share an error may have been rejected even when the song is common.

## License

The lyrics remain the property of their rights holders, and LRCLIB records are
user-contributed. This dataset is not licensed for redistribution.
