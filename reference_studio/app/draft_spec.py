"""Draft a starting recreation spec straight from the analysis.

This is scaffolding, not a finished recreation.  It lays one placeholder card
per detected shot at the right time, with the transition and camera motion the
analysis saw, so the *timing* is right from the start.  Replace the cues with
the real content by hand (or ask me to) and the spec turns into a real scene.
"""

from __future__ import annotations

PALETTE_FALLBACK = ["#58c4dd", "#ffff00", "#83c167", "#fc6255", "#cd7849"]


def draft_spec(analysis: dict, source_name: str = "") -> dict:
    meta = analysis["meta"]
    shots = analysis["shots"]
    duration = round(float(meta.get("duration") or 5.0), 3)
    palette = [c for c in analysis.get("palette", []) if c.lower() not in ("#333333", "#000000")]
    accents = (palette + PALETTE_FALLBACK)[:5]

    cues: list[dict] = []
    camera_moves: list[dict] = []

    for shot in shots:
        i = shot["index"]
        t0 = shot["t0"]
        t1 = shot["t1"]
        length = max(t1 - t0, 0.2)
        accent = accents[i % len(accents)]
        transition = shot["transition"]
        enter_anim = {"fade": "fade", "dissolve": "fade", "cut": "appear", "start": "fade"}.get(
            transition, "fade"
        )
        enter_dur = 0.5 if transition in ("fade", "dissolve", "start") else 0.12

        cues.append(
            {
                "id": f"shot{i}",
                "label": f"reference shot {i} ({shot['motion']['kind']}, {length:.2f}s)",
                "type": "rect",
                "width": 6.0,
                "height": 3.4,
                "color": accent,
                "stroke_width": 3,
                "at": [0, 0.6],
                "enter": {"t": round(t0, 3), "dur": round(enter_dur, 3), "anim": enter_anim},
                "exit": {
                    "t": round(max(t1 - 0.25, t0 + 0.1), 3),
                    "dur": 0.25,
                    "anim": "fade" if transition != "cut" else "appear",
                },
            }
        )
        cues.append(
            {
                "id": f"shot{i}-label",
                "type": "text",
                "text": f"shot {i}  -  {shot['motion']['kind']}",
                "scale": 0.7,
                "color": "#ffffff",
                "at": [0, -1.6],
                "enter": {"t": round(t0 + 0.05, 3), "dur": 0.2, "anim": "fade"},
                "exit": {"t": round(max(t1 - 0.2, t0 + 0.1), 3), "dur": 0.2, "anim": "fade"},
            }
        )

        kind = shot["motion"]["kind"]
        if kind in ("pan-x", "pan-y") and length > 0.6:
            shift = [-3.0, 0] if kind == "pan-x" else [0, -1.5]
            camera_moves.append({"t": round(t0, 3), "dur": round(length, 3), "shift": shift})
        elif kind == "zoom-in" and length > 0.6:
            camera_moves.append({"t": round(t0, 3), "dur": round(length, 3), "scale": 1.6})
        elif kind == "zoom-out" and length > 0.6:
            camera_moves.append({"t": round(t0, 3), "dur": round(length, 3), "scale": 0.7})

    spec = {
        "title": f"Draft recreation of {source_name}".strip(),
        "source_video": source_name,
        "fps": 30,
        "duration": duration,
        "background": "#333333",
        "cues": cues,
    }
    if camera_moves:
        spec["camera"] = {"moves": camera_moves}
    return spec
