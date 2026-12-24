"""The checks. Each one returns a finding and never decides about delivery itself."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from pathlib import Path

from reelcheck import media
from reelcheck.config import Config, Limits
from reelcheck.media import Info, MediaError, Signals, Span


class Status(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    WAIVED = "waived"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class Finding:
    check: str
    status: Status
    detail: str
    waiver: str | None = None


@dataclass
class Clip:
    path: Path
    info: Info
    limits: Limits
    signals: Signals | None = None
    decode_error: str = ""


class CannotCheck(Exception):
    """The check could not run. Reported as skipped, which never counts as a pass."""


Result = tuple[bool, str]
CHECKS: dict[str, Callable[[Clip], Result]] = {}


def check(name: str):
    def register(function: Callable[[Clip], Result]):
        CHECKS[name] = function
        return function
    return register


def _video(clip: Clip) -> dict:
    if not clip.info.video:
        raise CannotCheck("no video stream")
    return clip.info.video


def _audio(clip: Clip) -> dict:
    if not clip.info.audio:
        raise CannotCheck("no audio stream")
    return clip.info.audio


def _signals(clip: Clip) -> Signals:
    if clip.signals is None:
        raise CannotCheck(clip.decode_error or "the file was not decoded")
    return clip.signals


def _spans(spans: list[Span], limit: float, what: str) -> Result:
    bad = [s for s in spans if s.length > limit]
    if not bad:
        return True, f"none longer than {limit:g} s"
    shown = ", ".join(f"{s.start:.1f} to {s.end:.1f} s" for s in bad[:3])
    more = f" and {len(bad) - 3} more" if len(bad) > 3 else ""
    return False, f"{what} at {shown}{more}"


@check("streams")
def streams(clip: Clip) -> Result:
    missing = [n for n, s in (("video", clip.info.video), ("audio", clip.info.audio)) if not s]
    return not missing, f"missing: {', '.join(missing)}" if missing else "video and audio"


@check("format")
def format_(clip: Clip) -> Result:
    video, limits = _video(clip), clip.limits
    codec, pixels = video.get("codec_name", "?"), video.get("pix_fmt", "?")
    good = codec in limits.video_codecs and pixels in limits.pixel_formats
    return good, f"{codec}, {pixels}"


@check("size")
def size(clip: Clip) -> Result:
    video, limits = _video(clip), clip.limits
    width, height = video["width"], video["height"]
    rotation = next((abs(int(d["rotation"])) for d in video.get("side_data_list", [])
                     if "rotation" in d), 0)
    if rotation % 180 == 90:
        width, height = height, width
    good = (width, height) == (limits.width, limits.height)
    return good, f"{width}x{height}" + ("" if good else f", want {limits.width}x{limits.height}")


@check("fps")
def fps(clip: Clip) -> Result:
    _video(clip)
    rate, limits = clip.info.fps, clip.limits
    if not rate:
        raise CannotCheck("the file does not state a frame rate")
    # 23.976 and 59.94 are normal broadcast rates, so allow a small margin.
    return limits.min_fps - 0.05 <= rate <= limits.max_fps + 0.05, f"{rate:.2f} fps"


@check("duration")
def duration(clip: Clip) -> Result:
    seconds, limits = clip.info.duration, clip.limits
    if seconds <= 0:
        raise CannotCheck("the file does not state its length")
    good = limits.min_duration <= seconds <= limits.max_duration
    want = "" if good else f", want {limits.min_duration:g} to {limits.max_duration:g} s"
    return good, f"{seconds:.1f} s{want}"


@check("sync")
def sync(clip: Clip) -> Result:
    video, audio = _video(clip), _audio(clip)
    try:
        gap = abs(float(video["duration"]) - float(audio["duration"]))
    except KeyError:
        raise CannotCheck("the container does not store stream lengths") from None
    return gap <= clip.limits.max_sync_gap, f"picture and sound lengths differ by {gap:.2f} s"


@check("faststart")
def faststart(clip: Clip) -> Result:
    first = media.index_comes_first(clip.path)
    if first is None:
        raise CannotCheck("not an MP4 or MOV file")
    return first, "plays while downloading" if first else "index is at the end of the file"


@check("loudness")
def loudness(clip: Clip) -> Result:
    _audio(clip)
    value, limits = _signals(clip).loudness, clip.limits
    if value is None:
        raise CannotCheck("no loudness reading")
    good = abs(value - limits.loudness) <= limits.loudness_tolerance
    want = f", want {limits.loudness:g} ±{limits.loudness_tolerance:g}"
    return good, f"{value:.1f} LUFS" + ("" if good else want)


@check("peak")
def peak(clip: Clip) -> Result:
    _audio(clip)
    value, limit = _signals(clip).true_peak, clip.limits.max_true_peak
    if value is None:
        raise CannotCheck("no peak reading")
    return value <= limit, f"{value:.1f} dBTP" + ("" if value <= limit else f", limit {limit:g}")


@check("silence")
def silence(clip: Clip) -> Result:
    _audio(clip)
    return _spans(_signals(clip).silences, clip.limits.max_silence, "silent")


@check("black")
def black(clip: Clip) -> Result:
    _video(clip)
    return _spans(_signals(clip).blacks, clip.limits.max_black, "black")


@check("freeze")
def freeze(clip: Clip) -> Result:
    _video(clip)
    return _spans(_signals(clip).freezes, clip.limits.max_freeze, "frozen")


def run(path: Path, config: Config, today: date | None = None) -> list[Finding]:
    today = today or date.today()
    try:
        clip = Clip(path, media.probe(path), config.limits)
    except MediaError as error:
        return [Finding(name, Status.SKIPPED, str(error)) for name in CHECKS]
    try:
        clip.signals = media.analyse(path, clip.info, config.limits)
    except MediaError as error:
        clip.decode_error = str(error)
    return [_waive(_one(name, function, clip), path, config, today)
            for name, function in CHECKS.items()]


def _one(name: str, function: Callable[[Clip], Result], clip: Clip) -> Finding:
    try:
        good, detail = function(clip)
    except CannotCheck as reason:
        return Finding(name, Status.SKIPPED, str(reason))
    return Finding(name, Status.PASS if good else Status.FAIL, detail)


def _waive(finding: Finding, path: Path, config: Config, today: date) -> Finding:
    if finding.status is Status.PASS:
        return finding
    for waiver in config.waivers:
        if waiver.covers(finding.check, path, today):
            return replace(finding, status=Status.WAIVED, waiver=waiver.reason)
    return finding


def exit_code(findings: list[Finding]) -> int:
    """0 ready, 1 a check failed, 2 a check could not run."""
    statuses = {f.status for f in findings}
    if Status.FAIL in statuses:
        return 1
    return 2 if Status.SKIPPED in statuses or not findings else 0
