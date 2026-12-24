import subprocess
from datetime import date
from pathlib import Path

import pytest

from reelcheck.checks import CHECKS, Clip, Finding, Status, _one, exit_code, run
from reelcheck.config import Config, Limits, Waiver
from reelcheck.media import Info


def statuses(path, config=None, **kwargs):
    return {f.check: f.status for f in run(path, config or Config(), **kwargs)}


def test_good_clip_passes_every_check(make_clip):
    findings = run(make_clip("good.mp4"), Config())
    assert [f for f in findings if f.status is not Status.PASS] == []
    assert exit_code(findings) == 0


@pytest.mark.parametrize(
    ("name", "options", "broken"),
    [
        ("quiet.mp4", {"gain": -12}, {"loudness"}),
        ("hot.mp4", {"gain": 18}, {"loudness", "peak"}),
        ("gap.mp4", {"af": "volume=0:enable='between(t,2,4.5)'"}, {"silence"}),
        ("black.mp4", {"vf": "drawbox=color=black:t=fill:enable='between(t,1,2)'"}, {"black"}),
        ("small.mp4", {"vf": "scale=720:1280"}, {"size"}),
        ("short.mp4", {"d": 3}, {"duration"}),
        ("slow.mp4", {"vf": "fps=12"}, {"fps"}),
        ("444.mp4", {"extra": ("-pix_fmt", "yuv444p")}, {"format"}),
        ("late-index.mp4", {"extra": ("-movflags", "0")}, {"faststart"}),
        ("drift.mp4", {"af": "atrim=duration=5"}, {"sync"}),
    ],
)
def test_each_fault_is_caught_alone(make_clip, name, options, broken):
    found = statuses(make_clip(name, **options))
    assert {check for check, status in found.items() if status is Status.FAIL} == broken
    assert Status.SKIPPED not in found.values()


def test_freeze_that_runs_to_the_end_is_caught(make_clip):
    clip = make_clip("freeze.mp4", d=8, vf="trim=duration=2,tpad=stop_mode=clone:stop_duration=6")
    assert statuses(clip)["freeze"] is Status.FAIL


def test_small_object_moving_on_a_still_page_is_not_a_freeze(make_clip):
    # Explainer videos look like this: one marker moves, everything else stands still.
    clip = make_clip(
        "marker.mp4", d=8, picture="color=0xf6f1e4:size=1080x1920:rate=30:duration={d}[page];"
        "color=0xc0562a:size=40x40:rate=30:duration={d}[dot];"
        "[page][dot]overlay=x='100+90*t':y=900")
    assert statuses(clip)["freeze"] is Status.PASS


def test_missing_sound_fails_and_sound_checks_are_not_passes(make_clip):
    found = statuses(make_clip("mute.mp4", sound=False))
    assert found["streams"] is Status.FAIL
    assert {found[c] for c in ("loudness", "peak", "silence", "sync")} == {Status.SKIPPED}


def test_unreadable_file_is_never_ready(tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"this is not a video")
    findings = run(broken, Config())
    assert len(findings) == len(CHECKS)
    assert exit_code(findings) == 2


@pytest.mark.parametrize(("seconds", "expected"), [(6, Status.PASS), (3, Status.FAIL)])
def test_streamed_file_without_a_stored_length_is_measured(tmp_path, seconds, expected):
    # Matroska written to a pipe cannot go back and store its length in the header.
    clip = tmp_path / f"streamed-{seconds}.mkv"
    with clip.open("wb") as out:
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
             f"testsrc2=size=1080x1920:rate=30:duration={seconds}", "-c:v", "libx264",
             "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-f", "matroska", "-"],
            stdout=out, check=True)
    finding = next(f for f in run(clip, Config()) if f.check == "duration")
    assert finding.status is expected
    assert finding.detail.startswith(f"{seconds}.0 s")


def test_unknown_length_is_skipped_not_failed():
    clip = Clip(Path("x.mkv"), Info(duration=0.0, video=None, audio=None), Limits())
    assert _one("duration", CHECKS["duration"], clip).status is Status.SKIPPED


def test_waiver_keeps_the_reason_and_can_expire(make_clip):
    clip = make_clip("quiet.mp4", gain=-12)
    waiver = Waiver("loudness", "whisper scene", file="quiet*", expires=date(2026, 12, 31))
    config = Config(waivers=(waiver,))

    before = run(clip, config, today=date(2026, 12, 31))
    assert exit_code(before) == 0
    assert next(f.waiver for f in before if f.check == "loudness") == "whisper scene"
    assert exit_code(run(clip, config, today=date(2027, 1, 1))) == 1


def test_waiver_for_another_file_does_not_apply():
    waiver = Waiver("loudness", "whisper scene", file="other.mp4")
    assert not waiver.covers("loudness", Path("quiet.mp4"), date(2026, 12, 21))


def test_exit_codes():
    def codes(*values):
        return exit_code([Finding("x", status, "") for status in values])

    assert codes(Status.PASS, Status.WAIVED) == 0
    assert codes(Status.PASS, Status.SKIPPED) == 2
    assert codes(Status.SKIPPED, Status.FAIL) == 1
    assert exit_code([]) == 2
