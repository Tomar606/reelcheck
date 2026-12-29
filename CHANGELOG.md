# Changelog

## 0.1.2 (2026-12-29)

GitHub Action

- `paths` accepts one path per line, so file and folder names with spaces work. A single line is still split on spaces.
- New `report-name` input, so the action can run more than once in a workflow run without the report uploads colliding.

## 0.1.1 (2026-12-25)

Fixes

- A folder scan skips hidden files, such as the `._clip.mp4` copies macOS leaves on shared drives.
- Files whose header does not store their length, such as streamed Matroska or WebM, are measured from packet timestamps instead of failing the duration check at 0 s. If no length can be found, the duration check reports that it cannot check the file.

## 0.1.0 (2026-12-21)

First release.

- 12 checks: streams, format, size, frame rate, duration, sync, faststart, loudness, peak, silence, black and freeze
- Profiles for reels, shorts and landscape
- Waivers with a reason and an optional expiry date
- Terminal, JSON and HTML reports
- GitHub Action
