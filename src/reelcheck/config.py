"""Limits, profiles and waivers, read from reelcheck.toml when there is one."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields, replace
from datetime import date
from fnmatch import fnmatch
from pathlib import Path


class ConfigError(ValueError):
    """The config file is wrong. Raised early, so a typo never loosens a check."""


@dataclass(frozen=True)
class Limits:
    width: int = 1080
    height: int = 1920
    video_codecs: tuple[str, ...] = ("h264",)
    pixel_formats: tuple[str, ...] = ("yuv420p", "yuvj420p")
    min_fps: float = 24.0
    max_fps: float = 60.0
    min_duration: float = 5.0
    max_duration: float = 90.0
    loudness: float = -14.0
    loudness_tolerance: float = 1.5
    max_true_peak: float = -1.0
    max_silence: float = 1.5
    max_black: float = 0.3
    max_freeze: float = 4.0
    # How different two frames must be to count as movement. At ffmpeg's default of
    # -60 dB, one small object moving on a still page is reported as a freeze.
    freeze_noise_db: float = -70.0
    max_sync_gap: float = 0.15
    # Share of the frame that app buttons and captions cover. Drawn on the
    # report frames for a person to judge; not a pass or fail check.
    ui_top: float = 0.12
    ui_bottom: float = 0.20
    ui_right: float = 0.12


PROFILES: dict[str, Limits] = {
    "reels": Limits(),
    "shorts": Limits(max_duration=180.0),
    "landscape": Limits(
        width=1920, height=1080, max_duration=3600.0, ui_top=0.0, ui_bottom=0.0, ui_right=0.0
    ),
}


@dataclass(frozen=True)
class Waiver:
    check: str
    reason: str
    file: str = "*"
    expires: date | None = None

    def covers(self, check: str, path: Path, today: date) -> bool:
        if self.expires and today > self.expires:
            return False
        return self.check == check and fnmatch(path.name, self.file)


@dataclass(frozen=True)
class Config:
    limits: Limits = field(default_factory=Limits)
    waivers: tuple[Waiver, ...] = ()
    profile: str = "reels"


def load(path: Path | None, profile: str | None, known_checks: set[str]) -> Config:
    raw: dict = {}
    if path is not None:
        try:
            raw = tomllib.loads(path.read_text(encoding="utf-8"))
        except OSError as error:
            raise ConfigError(f"cannot read {path}: {error.strerror}") from error
        except tomllib.TOMLDecodeError as error:
            raise ConfigError(f"{path}: {error}") from error

    unknown = set(raw) - {"profile", "limits", "waive"}
    if unknown:
        raise ConfigError(f"unknown setting: {', '.join(sorted(unknown))}")

    name = profile or raw.get("profile", "reels")
    if name not in PROFILES:
        raise ConfigError(f"unknown profile '{name}', use one of: {', '.join(PROFILES)}")
    limits = _limits(PROFILES[name], raw.get("limits", {}))
    waivers = tuple(_waiver(item, known_checks) for item in raw.get("waive", []))
    return Config(limits=limits, waivers=waivers, profile=name)


def _limits(base: Limits, overrides: dict) -> Limits:
    allowed = {f.name for f in fields(Limits)}
    unknown = set(overrides) - allowed
    if unknown:
        raise ConfigError(f"unknown limit: {', '.join(sorted(unknown))}")
    values = {}
    for key, value in overrides.items():
        if isinstance(getattr(base, key), tuple):
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise ConfigError(f"limit '{key}' must be a list of names")
            values[key] = tuple(value)
        elif isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError(f"limit '{key}' must be a number")
        else:
            values[key] = value
    return replace(base, **values)


def _waiver(item: dict, known_checks: set[str]) -> Waiver:
    unknown = set(item) - {"check", "reason", "file", "expires"}
    if unknown:
        raise ConfigError(f"unknown waiver setting: {', '.join(sorted(unknown))}")
    check = item.get("check")
    if check not in known_checks:
        raise ConfigError(f"waiver names an unknown check: {check!r}")
    if not str(item.get("reason", "")).strip():
        raise ConfigError(f"waiver for '{check}' needs a reason")
    expires = item.get("expires")
    if expires is not None and type(expires) is not date:
        raise ConfigError(f"waiver for '{check}': write expires as a date, like 2027-01-31")
    return Waiver(check=check, reason=item["reason"].strip(), file=item.get("file", "*"),
                  expires=expires)
