"""Command line entry point."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from reelcheck import __version__, config, report
from reelcheck.checks import CHECKS, exit_code, run

VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        # argparse uses 2, which here means "a check could not run".
        self.print_usage(sys.stderr)
        self.exit(64, f"{self.prog}: {message}\n")


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="reelcheck",
        description="Check short videos before they are published.",
        epilog="Exit code: 0 ready, 1 a check failed, 2 a check could not run, 64 wrong usage.",
    )
    parser.add_argument("paths", nargs="+", type=Path, help="video files or folders")
    parser.add_argument("--profile", choices=config.PROFILES, help="preset limits (default: reels)")
    parser.add_argument("--config", type=Path,
                        help="settings file (default: ./reelcheck.toml when it exists)")
    parser.add_argument("--json", type=Path, metavar="FILE", help="write results as JSON")
    parser.add_argument("--html", type=Path, metavar="FILE", help="write a page to review by eye")
    parser.add_argument("--version", action="version", version=f"reelcheck {__version__}")
    return parser


def _expand(paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            # Skip hidden files, such as the "._clip.mp4" copies macOS leaves on shared drives.
            files += sorted(p for p in path.iterdir() if p.is_file()
                            and not p.name.startswith(".") and p.suffix.lower() in VIDEO_SUFFIXES)
        elif path.is_file():
            files.append(path)
        else:
            raise config.ConfigError(f"no such file or folder: {path}")
    if not files:
        raise config.ConfigError("no video files found")
    return list(dict.fromkeys(files))


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    default = Path("reelcheck.toml")
    settings_file = args.config or (default if default.is_file() else None)
    try:
        files = _expand(args.paths)
        settings = config.load(settings_file, args.profile, set(CHECKS))
    except config.ConfigError as error:
        print(f"reelcheck: {error}", file=sys.stderr)
        return 64

    results = {path: run(path, settings) for path in files}
    print(report.terminal(results, sys.stdout.isatty() and "NO_COLOR" not in os.environ))
    if args.json:
        args.json.write_text(report.as_json(results, settings) + "\n", encoding="utf-8")
    if args.html:
        args.html.write_text(report.html(results, settings), encoding="utf-8")
    codes = {exit_code(findings) for findings in results.values()}
    return 1 if 1 in codes else max(codes)
