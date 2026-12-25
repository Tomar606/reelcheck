import json
from pathlib import Path

import pytest

from reelcheck import config
from reelcheck.checks import CHECKS
from reelcheck.cli import main
from reelcheck.media import parse_signals


def load(tmp_path, text, profile=None):
    path = tmp_path / "reelcheck.toml"
    path.write_text(text)
    return config.load(path, profile, set(CHECKS))


def test_limits_override_the_profile(tmp_path):
    loaded = load(tmp_path, 'profile = "shorts"\n[limits]\nloudness = -16\n')
    assert (loaded.limits.loudness, loaded.limits.max_duration) == (-16, 180.0)


@pytest.mark.parametrize("text", [
    "[limits]\nloudnes = -16",
    '[limits]\nloudness = "loud"',
    'profile = "cinema"',
    '[[waive]]\ncheck = "loudness"',
    '[[waive]]\ncheck = "colour"\nreason = "x"',
    '[[waive]]\ncheck = "peak"\nreason = "x"\nexpires = "soon"',
    "colour = 1",
    "not toml",
])
def test_mistakes_in_the_config_are_errors(tmp_path, text):
    with pytest.raises(config.ConfigError):
        load(tmp_path, text)


def test_open_spans_end_with_the_file():
    log = "silence_start: 1.5\nsilence_end: 4 | silence_duration: 2.5\nsilence_start: 8\n"
    assert [(s.start, s.end) for s in parse_signals(log, 10).silences] == [(1.5, 4), (8, 10)]


def test_cli_checks_a_folder_and_writes_both_reports(make_clip, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "out"
    folder.mkdir()
    (folder / "a.mp4").symlink_to(make_clip("good.mp4"))
    (folder / "b.mp4").symlink_to(make_clip("quiet.mp4", gain=-12))
    assert main([str(folder), "--json", "r.json", "--html", "r.html"]) == 1

    data = json.loads((tmp_path / "r.json").read_text())
    assert [f["verdict"] for f in data["files"]] == ["ready", "blocked"]
    page = (tmp_path / "r.html").read_text()
    assert page.count("<figure>") == 14
    assert "1 ready, 1 blocked" in capsys.readouterr().out


def test_folder_scan_skips_hidden_files(make_clip, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "exports"
    folder.mkdir()
    (folder / "clip.mp4").symlink_to(make_clip("good.mp4"))
    (folder / "._clip.mp4").write_bytes(b"macOS metadata, not a video")
    (folder / "notes.txt").write_text("not a video either")
    assert main([str(folder), "--json", "r.json"]) == 0
    data = json.loads((tmp_path / "r.json").read_text())
    assert [Path(f["file"]).name for f in data["files"]] == ["clip.mp4"]


def test_cli_usage_errors(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["missing.mp4"]) == 64
    assert main([str(tmp_path)]) == 64
    assert "no video files" in capsys.readouterr().err


def test_wrong_flags_do_not_look_like_a_skipped_check():
    with pytest.raises(SystemExit) as stopped:
        main(["--nope"])
    assert stopped.value.code == 64


def test_version_matches_the_package_and_the_readme():
    import tomllib

    from reelcheck import __version__

    root = Path(__file__).resolve().parent.parent
    stated = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    assert __version__ == stated
    assert f"Tomar606/reelcheck@v{stated}" in (root / "README.md").read_text()
