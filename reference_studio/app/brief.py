"""A markdown recreation brief: the notes I read before writing a scene.

This is the human-readable half of the analysis.  It exists because hand-writing
a ManimGL scene from a reference is a reading task first -- what are the shots,
how long is each beat, does the camera move, what is the palette.
"""

from __future__ import annotations

from pathlib import Path

MOTION_NOTES = {
    "static": "locked off; nothing moves at the frame level",
    "pan-x": "content travels horizontally -- reads as a camera pan or a slide transition",
    "pan-y": "content travels vertically -- reads as a scroll or a slide transition",
    "zoom-in": "content grows -- reads as a push-in / zoom",
    "zoom-out": "content shrinks -- reads as a pull-out / zoom out",
    "rotate": "content rotates between samples",
    "unknown": "too few trackable features to tell (flat or full-frame imagery)",
}


def _fmt_time(t: float) -> str:
    m, s = divmod(t, 60)
    return f"{int(m):d}:{s:05.2f}"


def build_brief(video: dict, analysis: dict, spec: dict | None = None) -> str:
    meta = analysis["meta"]
    shots = analysis["shots"]
    lines: list[str] = []

    lines.append(f"# Recreation brief -- {video['filename']}")
    lines.append("")
    lines.append("| | |")
    lines.append("|---|---|")
    lines.append(f"| duration | {meta['duration']:.2f}s ({_fmt_time(meta['duration'])}) |")
    lines.append(f"| resolution | {meta['width']}x{meta['height']} |")
    lines.append(f"| frame rate | {meta['fps']} fps |")
    lines.append(f"| frames | {meta['frame_count']} |")
    lines.append(f"| size | {meta['size_bytes'] / 1048576:.2f} MB |")
    lines.append(f"| shots detected | {len(shots)} |")
    lines.append(f"| frames sampled | {analysis['sampling']['samples']} |")
    lines.append("")

    lines.append("## Palette")
    lines.append("")
    swatches = "  ".join(f"`{c}`" for c in analysis.get("palette", []))
    lines.append(swatches or "n/a")
    lines.append("")
    lines.append(
        "manimgl renders on `#333333` by default. Anything close to that in the "
        "reference is the background; pull the accent colours from the list above "
        "with `set_color(\"#...\")`."
    )
    lines.append("")

    lines.append("## Camera motion")
    lines.append("")
    if analysis.get("motion_kinds"):
        for kind, count in sorted(analysis["motion_kinds"].items(), key=lambda kv: -kv[1]):
            lines.append(f"- **{kind}** x{count} -- {MOTION_NOTES.get(kind, kind)}")
    else:
        lines.append("- no motion measured")
    lines.append("")

    lines.append("## Shots")
    lines.append("")
    lines.append("| # | in | out | length | starts with | motion | brightness | dominant colours |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for shot in shots:
        length = shot["t1"] - shot["t0"]
        motion = shot["motion"]["kind"]
        colours = " ".join(f"`{c}`" for c in shot["palette"][:4])
        lines.append(
            f"| {shot['index']} | {_fmt_time(shot['t0'])} | {_fmt_time(shot['t1'])} "
            f"| {length:.2f}s | {shot['transition']} | {motion} | {shot['brightness']:.2f} | {colours} |"
        )
    lines.append("")

    lines.append("## Beat sheet (a starting rhythm for the scene)")
    lines.append("")
    lines.append("Use these as `run_time` / `self.wait()` targets, then adjust by ear.")
    lines.append("")
    lines.append("```python")
    for shot in shots:
        length = shot["t1"] - shot["t0"]
        lines.append(f"# beat {shot['index']}: {shot['transition']:8s} {length:.2f}s  ({shot['motion']['kind']})")
        lines.append(f"self.play(...)  # ~{max(length * 0.6, 0.3):.2f}s")
        lines.append(f"self.wait({max(length * 0.4, 0.1):.2f})")
    lines.append("```")
    lines.append("")

    lines.append("## What the brief cannot tell you")
    lines.append("")
    lines.append(
        "- **Content.** The analysis measures colour, motion and boundaries. It does not "
        "read text on screen or understand what the diagram means. Look at the contact "
        "sheet and the frame thumbnails for that."
    )
    lines.append(
        "- **Layering.** Which element is on top, and what moves relative to what, has to "
        "come from reading the frames."
    )
    lines.append(
        "- **Type.** Fonts, weights and maths notation are a hand decision -- `Text` vs "
        "`Tex`, and which parts deserve real LaTeX."
    )
    lines.append("")

    if spec:
        lines.append("## Current recreation spec")
        lines.append("")
        lines.append(
            f"{len(spec.get('cues', []))} cues, "
            f"{spec.get('duration', 'auto')}s nominal duration."
        )
        lines.append("")
        for cue in spec.get("cues", []):
            enter = cue.get("enter") or {}
            exit_ = cue.get("exit") or {}
            lines.append(
                f"- `{cue.get('id', '?')}` ({cue.get('type', '?')}) at "
                f"t={enter.get('t', 0)}s +{enter.get('dur', 0.5)}s "
                f"({enter.get('anim', 'fade')}), out t={exit_.get('t', '-')}s"
            )
        lines.append("")

    return "\n".join(lines)


def write_brief(video_dir: Path, video: dict, analysis: dict, spec: dict | None = None) -> Path:
    path = video_dir / "brief.md"
    path.write_text(build_brief(video, analysis, spec))
    return path
