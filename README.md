# reelcheck

[![CI](https://github.com/Tomar606/reelcheck/actions/workflows/ci.yml/badge.svg)](https://github.com/Tomar606/reelcheck/actions/workflows/ci.yml)

A release gate for short vertical videos. One command decodes a finished clip and tells you whether it is ready to publish, and why not.

It was written with exam explainers in mind: Hindi captions, one diagram that barely moves, a narrator, and too many clips a week to watch each one twice.

![Report for a draft clip and a final clip of a physics explainer. The draft is blocked for quiet sound and a silent gap, and its caption sits under the app buttons.](docs/report.png)

```console
$ reelcheck projectile-draft.mp4 projectile-final.mp4 --html report.html
projectile-draft.mp4: blocked
  pass     size       1080x1920
  fail     loudness   -25.1 LUFS, want -14 ±1.5
  fail     silence    silent at 3.0 to 5.6 s
  pass     freeze     none longer than 4 s
  ...
projectile-final.mp4: ready
  ...
1 blocked, 1 ready
```

## Install

You need Python 3.11 or newer and [ffmpeg](https://ffmpeg.org/download.html). There are no Python dependencies.

```bash
pip install git+https://github.com/Tomar606/reelcheck
```

## Use

```bash
reelcheck clip.mp4                         # one file
reelcheck exports/ --profile shorts        # every video in a folder, hidden files skipped
reelcheck clip.mp4 --html report.html      # a page to review by eye
reelcheck clip.mp4 --json report.json      # for scripts
```

| Exit code | Meaning |
|---|---|
| 0 | Ready: every check passed or was waived |
| 1 | Blocked: at least one check failed |
| 2 | Not proven: nothing failed, but a check could not run |
| 64 | Wrong flags, paths or settings |

## What it checks

| Check | Default for `reels` |
|---|---|
| `streams` | Has picture and sound |
| `format` | H.264, 4:2:0 |
| `size` | 1080x1920, after rotation |
| `fps` | 24 to 60 |
| `duration` | 5 to 90 s |
| `sync` | Picture and sound lengths within 0.15 s |
| `faststart` | Plays before it is fully downloaded |
| `loudness` | -14 LUFS, ±1.5 |
| `peak` | At most -1 dBTP |
| `silence` | No gap over 1.5 s |
| `black` | No black stretch over 0.3 s |
| `freeze` | No frozen picture over 4 s |

The defaults are common working values, not official platform rules. `shorts` allows 180 s. `landscape` is 1920x1080 and allows an hour.

## Settings

Put a `reelcheck.toml` next to your videos, or pass `--config`:

```toml
profile = "reels"

[limits]
loudness = -16
max_silence = 2.0

[[waive]]
check = "silence"
file = "poem-*.mp4"
reason = "Pauses between verses are intended"
expires = 2027-03-31
```

A misspelled limit is an error, not a silent no-op.

## Design decisions

**A check that did not run is not a pass.** If ffmpeg cannot decode a file, or a clip has no sound to measure, the check says `skipped` and the exit code is 2. A gate that goes green because it did nothing is worse than no gate.

**Waivers need a reason.** You can let a failure through, but the reason is printed in every report and the waiver can expire.

**Small movement counts as movement.** At ffmpeg's default freeze threshold (-60 dB), a dot travelling along a curve on a still page is reported as eight seconds of frozen video. That is a normal shot in an explainer, so the default here is -70 dB, with a test that holds it there.

**Some things stay with a person.** Whether a caption is hidden behind the like button depends on what is in the frame, so the tool does not guess. The HTML report shades those areas on seven frames and leaves the call to you.

**One decode.** Loudness, peak, silence, black and freeze all come from a single ffmpeg pass.

## Limits

- `sync` compares stream lengths. It does not detect lip sync that drifts mid-clip.
- A freeze in heavily recompressed video can be missed, because the encoder keeps changing pixels in a still picture. Raise `freeze_noise_db` to -50 for those files.
- The shaded areas are approximate. Apps move their buttons; adjust `ui_top`, `ui_bottom` and `ui_right`.

## In GitHub Actions

```yaml
- uses: Tomar606/reelcheck@v0.1.2
  with:
    paths: exports/
    profile: reels
```

The HTML report is attached to the run as `reelcheck-report`. Separate several paths with spaces, or put one per line when a name contains a space:

```yaml
- uses: Tomar606/reelcheck@v0.1.2
  with:
    paths: |
      final cuts
      intro clip.mp4
    report-name: reelcheck-final-cuts
```

Set `report-name` when you call the action more than once in a run, because two uploads with the same name collide.

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

Tests generate their own clips with ffmpeg, each with exactly one fault, and assert that only the matching check fails. The clips in the screenshot are rebuilt by [`docs/demo/make.sh`](docs/demo/make.sh).

## License

[MIT](LICENSE)
