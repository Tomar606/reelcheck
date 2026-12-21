"""Test clips are made with ffmpeg on the fly, so the repo carries no video files."""

import subprocess
from pathlib import Path

import pytest

PICTURE = "testsrc2=size=1080x1920:rate=30:duration={d}"
# A quiet and loud pattern with a steady level close to -14 LUFS.
SOUND = "sine=frequency=440:sample_rate=48000:duration={d},volume={gain}dB"


@pytest.fixture(scope="session")
def make_clip(tmp_path_factory):
    folder = tmp_path_factory.mktemp("clips")

    def make(name: str, d: float = 6, gain: float = 7.4, vf: str = "null", af: str = "anull",
             picture: str = PICTURE, sound: bool = True, extra: tuple = ()) -> Path:
        path = folder / name
        if path.exists():
            return path
        command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", picture.format(d=d)]
        if sound:
            command += ["-f", "lavfi", "-i", SOUND.format(d=d, gain=gain), "-af", af,
                        "-c:a", "aac"]
        command += ["-vf", vf, "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", *extra, str(path)]
        subprocess.run(command, check=True)
        return path

    return make
