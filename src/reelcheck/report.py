"""Terminal, JSON and HTML output."""

from __future__ import annotations

import base64
import json
from collections import Counter
from html import escape
from pathlib import Path

from reelcheck import media
from reelcheck.checks import Finding, Status, exit_code
from reelcheck.config import Config

COLOURS = {Status.PASS: "32", Status.FAIL: "31", Status.WAIVED: "33", Status.SKIPPED: "35"}
VERDICTS = {0: "ready", 1: "blocked", 2: "not proven"}
ORDER = [Status.FAIL, Status.SKIPPED, Status.WAIVED, Status.PASS]
Results = dict[Path, list[Finding]]


def terminal(results: Results, colour: bool) -> str:
    lines = []
    for path, findings in results.items():
        lines.append(f"{path.name}: {VERDICTS[exit_code(findings)]}")
        for f in findings:
            label = f"{f.status.value:<8}"
            if colour:
                label = f"\033[{COLOURS[f.status]}m{label}\033[0m"
            reason = f"  (waived: {f.waiver})" if f.waiver else ""
            lines.append(f"  {label} {f.check:<10} {f.detail}{reason}")
        lines.append("")
    count = Counter(VERDICTS[exit_code(f)] for f in results.values())
    lines.append(", ".join(f"{n} {name}" for name, n in count.items()))
    return "\n".join(lines)


def as_json(results: Results, config: Config) -> str:
    return json.dumps({
        "profile": config.profile,
        "files": [{
            "file": str(path),
            "verdict": VERDICTS[exit_code(findings)],
            "checks": [{"check": f.check, "status": f.status.value, "detail": f.detail,
                        **({"waiver": f.waiver} if f.waiver else {})} for f in findings],
        } for path, findings in results.items()],
    }, indent=2, ensure_ascii=False)


CSS = """
:root{color-scheme:light dark;--bg:#faf8f3;--ink:#1d1c19;--dim:#6d6a62;--line:#ddd8cc;
--pass:#2f6b4f;--fail:#b3321f;--waived:#96690c;--skipped:#74469b}
@media(prefers-color-scheme:dark){:root{--bg:#151412;--ink:#ece8df;--dim:#a09b90;--line:#35322c;
--pass:#7cc4a0;--fail:#f08a74;--waived:#e0b354;--skipped:#c39be6}}
*{box-sizing:border-box}
body{margin:0 auto;max-width:1060px;padding:40px 20px;background:var(--bg);color:var(--ink);
font:16px/1.5 system-ui,sans-serif}
h1{font-size:22px;margin:0 0 4px}h2{font-size:19px;margin:0;overflow-wrap:anywhere}
p{margin:0;color:var(--dim)}
section{border-top:1px solid var(--line);margin-top:32px;padding-top:24px}
.verdict{font-weight:600;margin:2px 0 16px}
.frames{display:flex;gap:10px;overflow-x:auto;padding-bottom:10px}
figure{margin:0;flex:none;width:132px}figcaption{font-size:13px;color:var(--dim)}
.shot{position:relative;border-radius:6px;overflow:hidden}.shot img{display:block;width:100%}
.ui{position:absolute;background:rgb(214 64 38/.34)}
table{border-collapse:collapse;width:100%;margin-top:16px}
td{padding:7px 14px 7px 0;border-top:1px solid var(--line);vertical-align:top;
overflow-wrap:anywhere}
td:first-child,td:nth-child(2){white-space:nowrap}
.pass{color:var(--pass)}.fail{color:var(--fail)}.waived{color:var(--waived)}
.skipped{color:var(--skipped)}td:first-child{font-weight:600}
"""


def html(results: Results, config: Config, frames: int = 7) -> str:
    sections = "".join(_section(path, findings, config, frames)
                       for path, findings in results.items())
    note = ("Shaded areas are where app buttons and captions usually sit. "
            "Keep text and faces out of them." if config.limits.ui_bottom else "")
    return (f'<!doctype html><html lang="en"><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width"><title>reelcheck report</title>'
            f"<style>{CSS}</style><h1>reelcheck report</h1>"
            f"<p>Profile: {escape(config.profile)}. {note}</p>{sections}</html>")


def _section(path: Path, findings: list[Finding], config: Config, frames: int) -> str:
    code = exit_code(findings)
    tone = {0: "pass", 1: "fail", 2: "skipped"}[code]
    rows = "".join(
        f'<tr><td class="{f.status.value}">{f.status.value}</td><td>{escape(f.check)}</td>'
        f"<td>{escape(f.detail)}{f'<br>Waived: {escape(f.waiver)}' if f.waiver else ''}</td></tr>"
        for f in sorted(findings, key=lambda f: ORDER.index(f.status)))
    return (f'<section><h2>{escape(path.name)}</h2><p class="verdict {tone}">{VERDICTS[code]}</p>'
            f'<div class="frames">{_frames(path, config, frames)}</div>'
            f"<table>{rows}</table></section>")


def _frames(path: Path, config: Config, count: int) -> str:
    try:
        length = media.probe(path).duration
    except media.MediaError:
        return ""
    if length <= 0:
        return ""
    limits, out = config.limits, []
    zones = "".join(
        f'<span class="ui" style="{style}"></span>' for share, style in (
            (limits.ui_top, f"top:0;left:0;right:0;height:{limits.ui_top:.0%}"),
            (limits.ui_bottom, f"bottom:0;left:0;right:0;height:{limits.ui_bottom:.0%}"),
            (limits.ui_right, f"right:0;top:{limits.ui_top:.0%};bottom:{limits.ui_bottom:.0%};"
                              f"width:{limits.ui_right:.0%}"),
        ) if share)
    for step in range(count):
        at = length * (step + 0.5) / count
        if image := media.frame(path, at):
            data = base64.b64encode(image).decode()
            out.append(f'<figure><div class="shot"><img alt="Frame at {at:.1f} s" '
                       f'src="data:image/jpeg;base64,{data}">{zones}</div>'
                       f"<figcaption>{at:.1f} s</figcaption></figure>")
    return "".join(out)
