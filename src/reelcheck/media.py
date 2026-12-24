"""Everything that talks to ffprobe and ffmpeg."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from reelcheck.config import Limits

NUMBER = r"(-?\d+(?:\.\d+)?|-?inf|nan)"


class MediaError(RuntimeError):
    """ffmpeg or ffprobe is missing, or could not read the file."""


@dataclass(frozen=True)
class Span:
    start: float
    end: float

    @property
    def length(self) -> float:
        return self.end - self.start


@dataclass
class Info:
    """What ffprobe says about the file, without decoding it."""

    duration: float
    video: dict | None
    audio: dict | None

    @property
    def fps(self) -> float | None:
        return _rate(self.video.get("avg_frame_rate")) if self.video else None


@dataclass
class Signals:
    """What one full decode of the file shows."""

    loudness: float | None = None
    true_peak: float | None = None
    silences: list[Span] = field(default_factory=list)
    blacks: list[Span] = field(default_factory=list)
    freezes: list[Span] = field(default_factory=list)


def _run(command: list[str], text: bool = True) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, capture_output=True, text=text, check=False)
    except FileNotFoundError as error:
        raise MediaError(f"{command[0]} is not installed or not on PATH") from error


def _last_line(text: str) -> str:
    lines = [line for line in text.strip().splitlines() if line.strip()]
    return lines[-1] if lines else "no error message"


def _rate(value: str | None) -> float | None:
    top, _, bottom = (value or "").partition("/")
    try:
        return float(top) / float(bottom or 1)
    except (ValueError, ZeroDivisionError):
        return None


def probe(path: Path) -> Info:
    result = _run(["ffprobe", "-v", "error", "-of", "json", "-show_format", "-show_streams",
                   str(path)])
    if result.returncode != 0:
        raise MediaError(f"ffprobe could not read the file: {_last_line(result.stderr)}")
    data = json.loads(result.stdout)
    streams = data.get("streams", [])

    def first(kind: str) -> dict | None:
        return next(
            (s for s in streams
             if s.get("codec_type") == kind and not s.get("disposition", {}).get("attached_pic")),
            None,
        )

    stated = data.get("format", {}).get("duration")
    return Info(
        duration=float(stated) if stated else _packet_end(path),
        video=first("video"),
        audio=first("audio"),
    )


def _packet_end(path: Path) -> float:
    """Length of a file whose header does not store it, such as a streamed Matroska or WebM.

    Reads packet timestamps without decoding. Returns 0.0 when even that gives nothing.
    """
    result = _run(["ffprobe", "-v", "error", "-show_entries", "packet=pts_time,duration_time",
                   "-of", "csv=p=0", str(path)])
    end = 0.0
    for line in result.stdout.splitlines():
        pts, _, length = line.partition(",")
        try:
            end = max(end, float(pts) + float(length or 0))
        except ValueError:
            continue
    return end


def analyse(path: Path, info: Info, limits: Limits) -> Signals:
    """Decode the file once and collect every time-based signal from that pass."""
    command = ["ffmpeg", "-hide_banner", "-nostats", "-xerror", "-i", str(path)]
    if info.video:
        command += ["-map", f"0:{info.video['index']}", "-vf",
                    f"blackdetect=d={limits.max_black}:pix_th=0.10,"
                    f"freezedetect=n={limits.freeze_noise_db}dB:d={limits.max_freeze}"]
    if info.audio:
        command += ["-map", f"0:{info.audio['index']}", "-af",
                    f"silencedetect=n=-50dB:d={limits.max_silence},"
                    f"ebur128=peak=true:framelog=quiet"]
    result = _run([*command, "-f", "null", "-"])
    if result.returncode != 0:
        raise MediaError(f"ffmpeg could not decode the file: {_last_line(result.stderr)}")
    return parse_signals(result.stderr, info.duration)


def parse_signals(log: str, duration: float) -> Signals:
    signals = Signals(
        silences=_spans(log, r"silence_start: ", r"silence_end: ", duration),
        freezes=_spans(log, r"freeze_start: ", r"freeze_end: ", duration),
        blacks=[Span(float(a), float(b)) for a, b in
                re.findall(rf"black_start:{NUMBER} black_end:{NUMBER}", log)],
    )
    summary = log.rpartition("Summary:")[2] if "Summary:" in log else ""
    if match := re.search(rf"\bI:\s+{NUMBER} LUFS", summary):
        signals.loudness = float(match[1])
    if match := re.search(rf"\bPeak:\s+{NUMBER} dBFS", summary):
        signals.true_peak = float(match[1])
    return signals


def _spans(log: str, start: str, end: str, duration: float) -> list[Span]:
    """Pair start and end marks. ffmpeg prints no end when the file ends first."""
    spans: list[Span] = []
    opened: float | None = None
    for match in re.finditer(rf"(?:({start})|({end})){NUMBER}", log):
        value = float(match[3])
        if match[1]:
            opened = max(value, 0.0)
        elif opened is not None:
            spans.append(Span(opened, value))
            opened = None
    if opened is not None:
        spans.append(Span(opened, max(duration, opened)))
    return spans


def index_comes_first(path: Path) -> bool | None:
    """True when an MP4 can start playing before it is fully downloaded.

    Walks the top-level boxes: 'moov' (the index) must come before 'mdat' (the data).
    Returns None for files that are not MP4 or MOV.
    """
    size = path.stat().st_size
    with path.open("rb") as handle:
        position = 0
        while position + 8 <= size:
            handle.seek(position)
            header = handle.read(16)
            length, kind = int.from_bytes(header[:4], "big"), header[4:8]
            if position == 0 and kind != b"ftyp":
                return None
            if kind == b"moov":
                return True
            if kind == b"mdat":
                return False
            if length == 1:
                length = int.from_bytes(header[8:16], "big")
            if length < 8:
                return None
            position += length
    return None


def frame(path: Path, at: float, width: int = 270) -> bytes | None:
    """One JPEG frame for the report, or None when it cannot be read."""
    result = _run(["ffmpeg", "-v", "error", "-ss", f"{at:.3f}", "-i", str(path), "-frames:v", "1",
                   "-vf", f"scale={width}:-2", "-c:v", "mjpeg", "-q:v", "5", "-f", "image2pipe",
                   "-"], text=False)
    return result.stdout if result.returncode == 0 and result.stdout else None
