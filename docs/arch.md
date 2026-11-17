# Architecture

This document describes how lrc-bench is put together as of the
`refactor: split pipeline and verify into focused modules` commit (#21), and
ends with suggestions for improving it. The README covers how to use the tool;
this covers how it works inside.

## Overview

lrc-bench is a small (about 1,100 lines of Python plus one HTML page)
single-user pipeline that turns a Spotify playlist into a hand-verified
benchmark of synced lyrics. It has three kinds of work:

1. **Collection**: fetch track metadata, find LRCLIB candidates, record the
   audio, and optionally force-align the lyrics as a hint.
2. **Review**: a person listens to each recording in a local web page and
   accepts one LRCLIB version or rejects them all.
3. **Publishing**: combine the accepted versions across playlists into one
   dataset, render its card, optionally separate vocals, and push to the Hub.

Every stage is a Typer command that reads and writes JSONL files in a data
directory. There is no database, no shared in-memory state between commands,
and no long-lived process apart from the review server. Stages resume by
checking what is already on disk.

## Components

### Module Dependencies

```mermaid
flowchart TD
    cli[cli.py<br/>Typer commands]

    subgraph Stages
        pipeline[pipeline.py<br/>tracks, match, record, align, separate]
        review[review.py<br/>local review server]
        dataset[dataset.py<br/>build and push]
    end

    subgraph Domain
        spotify[spotify.py<br/>embed-page scraper]
        lrclib[lrclib.py<br/>search client]
        match[match.py<br/>candidate filter]
        lrc[lrc.py<br/>LRC parser]
        metrics[metrics.py<br/>offset scoring]
        align[align.py<br/>Demucs + MMS]
        card[card.py<br/>dataset card]
        decisions[decisions.py<br/>review logs]
    end

    store[store.py<br/>JSONL files]
    init[__init__.py<br/>User-Agent]

    cli --> pipeline & review & dataset
    cli -.SEPARATORS.-> align

    pipeline --> spotify & lrclib & match & lrc & store
    pipeline -.lazy.-> align
    review --> decisions & lrc & metrics & store
    dataset --> card & decisions & lrc & store
    dataset -.types.-> lrclib & spotify
    card --> metrics
    card -.SEPARATORS.-> align

    match --> lrclib & spotify
    metrics --> lrc
    align --> lrc
    decisions --> store
    spotify & lrclib --> init
```

Dotted edges are imports of constants or types only, or imports deferred into
a function body. The deferred imports matter: they are how one package runs on
machines that have only some of its extras installed.

### External Dependencies

```mermaid
flowchart LR
    subgraph Core[core install: typer only]
        spotify & lrclib & review & dataset_build[dataset.build] & card
    end
    subgraph Record[extra: record, macOS arm64]
        sptdl[spt-dl]
    end
    subgraph Verify[extra: verify, cpu / mps / cuda]
        torch & demucs & torchaudio & uroman & soundfile
    end
    subgraph Hub[extra: hub]
        datasets & hfhub[huggingface_hub]
    end

    spotify -- HTTPS --> SP[(open.spotify.com/embed)]
    lrclib -- HTTPS --> LR[(lrclib.net/api)]
    pipeline_record[pipeline.record] --> sptdl --> App[Spotify desktop app<br/>via BlackHole loopback]
    pipeline_align[pipeline.align / separate] --> torch & demucs & torchaudio & uroman & soundfile
    dataset_push[dataset.push] --> datasets & hfhub --> HF[(Hugging Face Hub)]
```

| Extra    | Pulls in                                     | Used by                              | Where it runs                    |
|----------|----------------------------------------------|--------------------------------------|----------------------------------|
| (none)   | typer                                        | `tracks`, `match`, `review`, `build` | anywhere                         |
| `record` | spt-dl (private git dependency)              | `record`                             | macOS on Apple silicon           |
| `verify` | torch, torchaudio, demucs, uroman, soundfile | `align`, `separate`                  | Apple silicon or a Linux GPU box |
| `hub`    | datasets (and huggingface_hub)               | `push`                               | anywhere with Hub credentials    |

The standard library does the HTTP (`urllib`), the review server
(`http.server`), and the templating (`string.Template`).

### Module Responsibilities

| Module         | Role                                                                                      | State it touches                                            |
|----------------|-------------------------------------------------------------------------------------------|-------------------------------------------------------------|
| `cli.py`       | Parses options, picks defaults, guards `push` against public audio, prints a summary.     | none                                                        |
| `pipeline.py`  | The resumable collection stages.                                                          | `tracks`, `candidates`, `alignments`, audio and stem caches |
| `spotify.py`   | Reads `__NEXT_DATA__` JSON from embed pages; one request per playlist plus one per track. | network                                                     |
| `lrclib.py`    | `/api/search` with exponential backoff on 429 and 5xx.                                    | network                                                     |
| `match.py`     | Pure filter: synced, not instrumental, normalized title and artist, duration within tol.  | none                                                        |
| `lrc.py`       | Pure parser: stamps to `Line(start, end, text)`; blank lines end the previous line.       | none                                                        |
| `align.py`     | `Separator` (Demucs vocals) and `Aligner` (MMS forced alignment with star tokens).        | model weights                                               |
| `metrics.py`   | Pure scoring of aligned starts against LRC starts with a lopsided `Window`.               | none                                                        |
| `decisions.py` | Append-only decision and mark logs; latest entry wins.                                    | `decisions.jsonl`, `marks.jsonl`                            |
| `review.py`    | Threaded localhost HTTP server, JSON API, ranged FLAC streaming.                          | reads everything, appends decisions/marks                   |
| `dataset.py`   | Merges playlists into `dataset.jsonl`, writes card variants, pushes to the Hub.           | `dataset.jsonl`, `README*.md`, Hub                          |
| `card.py`      | Fills `dataset_card.md` with counts and the MMS baseline, per audio variant.              | none                                                        |
| `store.py`     | File names, JSONL read/write/append, playlist discovery, `settled()` mtime check.         | filesystem                                                  |

## Classes

The code is mostly functions over dicts read from JSONL. The few classes are
plain dataclasses for the domain records and two model wrappers.

```mermaid
classDiagram
    class Track {
        +str id
        +str title
        +list~str~ artists
        +int duration_ms
    }
    class Record {
        +int id
        +str track_name
        +str artist_name
        +str album_name
        +float duration
        +bool instrumental
        +str synced  (None if unsynced)
    }
    class Line {
        +float start
        +float end
        +str text
    }
    class Window {
        <<frozen>>
        +float early_s = 0.5
        +float late_s = 0.1
        +ok(off) bool
    }
    class Metrics {
        +int n_lines
        +int n_aligned
        +float frac_within
        +float median_abs_s
        +float median_signed_s
        +float score
    }
    class Separator {
        +str device
        +model
        +int sr
        +vocals(path) Tensor
    }
    class Aligner {
        +Separator sep
        +str device
        +model
        +dict dict
        +align_fn
        +rom
        +vocals(path) Tensor
        +align(wav, lines) tuple
        +words(text) list~str~
        +emission(wav) Tensor
    }

    Aligner *-- Separator : htdemucs
    Aligner ..> Line : aligns
    Metrics ..> Window : scored with
    Record ..> Line : lrc.parse(synced)
    Track "1" --> "0..6" Record : match.candidates
```

- `Track` comes from `spotify.py` and `Record` from `lrclib.py`. They are
  serialized with `asdict` and rebuilt with `Track(**d)` / `Record(**d)`
  wherever a stage needs typed access; elsewhere the dicts are used directly.
- `Line` is derived, never stored on its own; it is recomputed from the raw LRC
  each time with the Spotify duration as the last line's end.
- `Separator` collapses `htdemucs_ft`'s bag of four models to its one vocals
  model, so only a quarter of the bag runs.
- `Aligner.align` builds a token sequence with a `*` star token between lines
  to absorb ad-libs and instrumental gaps, computes emissions in 30 s chunks
  with 2 s of context, and maps each word span back to its line.

## Data

### Layout on Disk

```
data/                              # --data root
├── <playlist-id>/                 # one directory per playlist
│   ├── tracks.jsonl               # Track per line, rewritten by `tracks`
│   ├── candidates.jsonl           # {track, candidates: [Record]}, appended by `match`
│   ├── alignments.jsonl           # {track_id, candidates: [{lrclib_id, aligned, score}]}
│   ├── decisions.jsonl            # {track_id, lrclib_id | null, at}   (in git)
│   └── marks.jsonl                # {track_id, lrclib_id, bad, at}     (in git)
├── dataset.jsonl                  # combined accepted rows, written by `build`
├── README.md                      # card, no audio
├── README.mix.md                  # card, recordings embedded
└── README.<model>.md              # card, vocals stems embedded
.cache/
├── audio/<track-id>.flac          # spt-dl recordings, shared by all playlists
└── vocals/<model>/<track-id>.flac # Demucs stems, written by `separate`
```

Only `decisions.jsonl` and `marks.jsonl` are versioned. They hold IDs and
timestamps only, so the repository never contains lyrics or audio, and
everything else can be regenerated from them plus the network.

### Entity Relationships

```mermaid
erDiagram
    PLAYLIST ||--o{ TRACK : "tracks.jsonl"
    TRACK ||--o{ CANDIDATE : "candidates.jsonl"
    TRACK ||--o| RECORDING : ".cache/audio"
    CANDIDATE ||--o| ALIGNMENT : "alignments.jsonl"
    TRACK ||--o{ DECISION : "decisions.jsonl (latest wins)"
    CANDIDATE ||--o{ MARK : "marks.jsonl (latest wins)"
    DECISION }o--o| CANDIDATE : "accepts"
    DECISION ||--o| DATASET_ROW : "build"
    RECORDING ||--o{ STEM : ".cache/vocals/<model>"
```

Keys are the 22-character Spotify track ID and the integer LRCLIB record ID.
Tracks can appear in several playlists; `build` deduplicates them by taking
the decision with the latest timestamp.

## Workflows

### End to End

```mermaid
flowchart TD
    URL([playlist URL]) --> T[tracks<br/>spotify.playlist_tracks]
    T -->|tracks.jsonl| M[match<br/>lrclib.search + match.candidates]
    M -->|candidates.jsonl| R[record<br/>spt-dl, real time]
    R -->|.cache/audio| A[align, optional<br/>Separator + Aligner]
    R --> V
    A -->|alignments.jsonl| V[review<br/>local server + player.html]
    V -->|decisions.jsonl, marks.jsonl| B[build<br/>all playlists]
    B -->|dataset.jsonl + cards| P0[push]
    B --> S[separate, optional<br/>Separator per model]
    S -->|.cache/vocals/model| P2["push --vocals model"]
    B --> P1["push --with-audio"]
    P0 & P1 & P2 --> HUB[(Hub datasets)]
```

`tracks`, `match`, `record`, `align`, and `review` work on one playlist
directory. `build`, `separate`, and `push` work on the whole data root.

### Resume Semantics

| Stage      | Skips work when                                         | Redo by                   |
|------------|---------------------------------------------------------|---------------------------|
| `tracks`   | never; overwrites `tracks.jsonl`                        | rerun                     |
| `match`    | the track ID is already in `candidates.jsonl`           | delete `candidates.jsonl` |
| `record`   | left to spt-dl, which writes `<track-id>.flac`          | delete the FLAC           |
| `align`    | the track ID is already in `alignments.jsonl`           | delete `alignments.jsonl` |
| `review`   | n/a; shows recordings that have `settled()` (60 s idle) | n/a                       |
| `build`    | never; rewrites `dataset.jsonl` and every card          | rerun                     |
| `separate` | the stem FLAC exists (written via `.part` rename)       | delete the stem           |
| `push`     | never; replaces the Hub dataset and card                | rerun                     |

### Match

```mermaid
flowchart LR
    T[Track] --> Q[lrclib.search<br/>title + first artist]
    Q -->|429 / 5xx| B[back off<br/>Retry-After or 5·2ⁿ s, ≤120 s] --> Q
    Q --> S[sort by abs duration diff]
    S --> F{synced?<br/>not instrumental?<br/>abs dur diff ≤ tol?<br/>norm title equal?<br/>artist whole-word match?}
    F -->|no| X[drop]
    F -->|yes| D{same LRC text<br/>already kept?}
    D -->|yes| X
    D -->|no| K[keep]
    K --> W[append to candidates.jsonl<br/>sleep 0.5 s]
```

### Align

```mermaid
sequenceDiagram
    participant P as pipeline.align
    participant S as Separator (htdemucs)
    participant A as Aligner (MMS_FA)
    participant F as alignments.jsonl

    P->>A: Aligner(device) loads Demucs, MMS, uroman once
    loop each recorded, unaligned track
        P->>S: vocals(flac)
        S-->>P: stereo stem at 44.1 kHz
        P->>P: mono, resample to 16 kHz
        loop each candidate
            P->>A: align(wav, lrc.parse(synced))
            A->>A: romanize, tokenize, interleave * tokens
            A->>A: emission in 30 s chunks with 2 s context
            A->>A: forced alignment, first word span per line
            A-->>P: starts[], mean token score
        end
        P->>F: append {track_id, candidates}
    end
```

The vocals are separated once per track and shared by all its candidates, but
the emission is recomputed per candidate even though it depends only on the
audio (see suggestions).

### Review

```mermaid
sequenceDiagram
    actor U as Reviewer
    participant B as Browser (player.html)
    participant H as Handler (review.py)
    participant D as data dir

    U->>B: open 127.0.0.1:8765
    B->>H: GET /
    H-->>B: player.html
    B->>H: GET /api/tracks
    H->>D: read candidates, alignments, decisions, marks
    H->>H: lrc.parse + metrics per version, sort by share of good lines
    H-->>B: {window, tracks[versions, status, choice]}
    B->>H: GET /audio/ID.flac with Range
    H-->>B: 206 partial content, 64 KiB chunks
    U->>B: B (mark), Enter (accept), X (reject)
    B->>H: POST /api/mark or /api/decision
    H->>D: validate IDs against candidates.jsonl
    alt marking the accepted version bad
        H-->>B: 409 Conflict
    else
        H->>D: append to marks.jsonl / decisions.jsonl
        H-->>B: {ok: true}
    end
    B->>B: advance to next undecided track
```

`/api/tracks` is rebuilt from disk on every request, so reloading the page
picks up new recordings and alignments without restarting the server.

### Build and Push

```mermaid
flowchart TD
    subgraph build
        PL[store.playlists root] --> L[per playlist:<br/>decisions.latest_timed<br/>+ candidates + alignments]
        L --> MG[merge by track ID,<br/>latest timestamp wins]
        MG --> ACC{lrclib_id<br/>not null?}
        ACC -->|yes| ROW[dataset.row:<br/>Track + Record + parsed lines]
        ROW --> DS[dataset.jsonl]
        MG --> CARD[card.render for each of<br/>None, mix, htdemucs, htdemucs_ft]
        DS --> CARD
        CARD --> RM[README.md, README.mix.md,<br/>README.htdemucs.md, ...]
    end
    subgraph push
        DS --> HFD[Dataset.from_list]
        HFD -->|"--with-audio or --vocals"| AU[add audio column,<br/>cast to Audio]
        HFD & AU --> PTH[push_to_hub private]
        RM --> UP[upload_file README.md<br/>replacing the bare card]
        PTH --> UP
    end
```

## Design Principles in the Code

- **Files are the interface.** Each stage's input and output is a JSONL file,
  which makes stages independently rerunnable, debuggable with `jq`, and
  portable between the Mac that records and a GPU box that aligns.
- **Append-only human state.** Decisions and marks are logs, never rewritten,
  so mistakes are fixed by appending and history survives.
- **Optional heavy dependencies.** Torch, Demucs, spt-dl, and `datasets` are
  imported inside functions, so the core install and CI need only Typer.
- **The aligner is a hint, not a judge.** Alignment orders versions and colors
  lines, but only a person's decision admits a row to the dataset.
- **Copyright by default.** Lyrics and audio stay out of git, pushes are
  private unless asked, and `push` refuses public audio.
- **Generated docs can't go stale.** The card's numbers come from the same rows
  that are pushed.

## Suggestions for Improvement

Roughly in priority order. The first group fixes real failure modes; the rest
are cleanups and extensions.

### Correctness and Robustness

1. **Make `build` survive a changed `candidates.jsonl`.** `dataset.build`
   indexes `cands[tid]` and then searches for the accepted `lrclib_id` with a
   bare `next(...)`. If `match` is rerun (a new `--tol`, or LRCLIB changed
   since the review) and a reviewed track or its accepted version disappears,
   `build` dies with a `KeyError` or `StopIteration` that doesn't say which
   track. The README's "run `tracks` and `match`, then `build`" recipe for
   rebuilding elsewhere depends on LRCLIB returning the same records. Two
   options, best first:
   - fetch accepted records by ID (`GET /api/get/{id}`) when they are missing
     from the candidates, so a decision is self-sufficient; or
   - fail with a clear message listing the affected track and LRCLIB IDs.

2. **Pin the accepted LRC's content, not just its ID.** LRCLIB records can be
   edited after review, so a rebuilt dataset may contain timings nobody
   listened to. Storing a short hash of `synced` in each decision lets `build`
   detect drift and flag the track for re-review.

3. **Protect the review API against cross-site requests.** The server binds to
   localhost, but any web page open in the same browser can `fetch` a
   `text/plain` POST to `127.0.0.1:8765/api/decision` without a CORS preflight,
   and the handler parses the body regardless of content type. Requiring
   `Content-Type: application/json` and checking that `Host` is
   `127.0.0.1:<port>` (which also blocks DNS rebinding of `/api/tracks`) closes
   this in a few lines.

4. **Realign when candidates change.** `align` skips any track already in
   `alignments.jsonl`, so versions added by a later `match` are never aligned
   and show no hint in review. Key the resume check on `(track_id, lrclib_id)`
   instead.

5. **Retry Spotify requests.** `spotify.entity` has no retry, and
   `playlist_tracks` makes one request per track, so a single transient error
   loses a 100-track fetch. Reuse `lrclib.retry_after`'s backoff (perhaps moved
   to a small `http.py`).

6. **Honor the LRC `[offset:]` tag.** `lrc.parse` ignores it. No current
   candidate uses it, but one that did would be silently shifted.

### Structure

7. **Centralize path conventions.** `audio / f"{tid}.flac"` appears in
   `pipeline`, `review`, and `dataset`, and the default cache paths live in
   `cli`. A small `Paths` (or a few functions in `store.py`) for recording,
   stem, and card paths would keep them from drifting.

8. **Type the stored rows.** Stages pass raw dicts (`r["track"]["id"]`,
   `c["album_name"]`) and rebuild dataclasses ad hoc. `TypedDict`s for
   `CandidateRow`, `AlignmentRow`, and `Decision`, or readers in `store.py`
   that return `Track` and `Record`, would let mypy catch schema mismatches
   between writer and reader, which are currently only caught at runtime.

9. **Give per-playlist commands a safer default.** `tracks` defaults `--data`
   to `data/`, the root that `build` scans, so forgetting the flag writes a
   playlist into the root and changes what `store.playlists` sees. Defaulting
   to `data/<playlist-id>` in `tracks`, and requiring `--data` (or remembering
   the last playlist) in `match`, `record`, `align`, and `review`, removes the
   footgun.

10. **Decouple `card` from `align`.** `card.py` imports `SEPARATORS` from
    `align.py` only for the list of model names. Moving the constant to a tiny
    shared module (or `store.py`) keeps the publishing side free of any
    import-time link to the ML module.

### Performance

11. **Reuse stems between `align` and `separate`.** Both run `htdemucs` over
    the same recordings. Having `align` write its stem to
    `.cache/vocals/htdemucs/` (and read it if present) saves one Demucs pass
    per track, which dominates align time on CPU and MPS.

12. **Compute the MMS emission once per track.** `Aligner.align` calls
    `self.emission(wav)` for every candidate, though it depends only on the
    audio. Computing it once in `pipeline.align` and passing it in cuts MMS
    work by the number of versions (up to 6×).

13. **Cache review payloads.** `/api/tracks` reparses every candidate's LRC on
    each load, and each POST rereads `candidates.jsonl` to validate IDs. This
    is fine at 142 tracks but grows linearly; caching keyed on file mtimes
    would keep the page instant for larger playlists.

### Testing and Tooling

14. **Cover the untested paths.** There are no tests for `pipeline`, `cli`,
    `card.audio_parts`, `lrclib.search`'s retry loop, or the review server's
    POST handler. Most can be tested without extras by faking `urlopen`,
    passing a stub client, and calling the handler through a real
    `ThreadingHTTPServer` on port 0. The `Aligner` token-to-line mapping could
    be tested with a fake emission and `align_fn`.

15. **Run mypy in CI.** The package ships `py.typed` and is annotated, but
    nothing checks it. Adding `mypy src` to `lint.yml` would catch the dict
    schema mismatches above once rows are typed.

16. **Version Hub releases.** `push` replaces the dataset in place. Tagging
    each push (`HfApi().create_tag`) with the build date or a dataset version,
    and noting it in the card, would let benchmark results cite a fixed
    revision.

### Benchmark Quality

17. **Record who reviewed and how.** Decisions carry a timestamp but no
    reviewer or tool version. If others help review, adding a reviewer field
    enables agreement statistics, and double-reviewing a sample would give
    the card an estimate of label noise.

18. **Flag near-duplicate versions at match time.** `match` deduplicates only
    identical LRC text, while review already pairs lines by normalized text to
    show "same timings as shown". Moving that comparison into `match` (or
    storing it in candidates) would shrink the review queue and make the
    "copies share errors" caveat measurable.
