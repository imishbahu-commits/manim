#!/usr/bin/env python3
"""End-to-end self test for Reference Studio.

Synthesises a reference clip with known structure, then drives the real HTTP
API through the whole pipeline: upload -> analyse -> draft spec -> save a
hand-written spec -> render preview -> generate manimgl scene -> compare.

    reference_studio/venv-python selftest.py     # or: python selftest.py

Exits non-zero on the first failed assertion.
"""

from __future__ import annotations

import io
import json
import os
import py_compile
import sys
import tempfile
from pathlib import Path

STUDIO_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(STUDIO_DIR))

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from app.config import SCENE_DIR

PASS, FAIL = [], []


def check(label: str, condition: bool, detail: str = "") -> None:
    (PASS if condition else FAIL).append(f"{label}{(' -- ' + detail) if detail else ''}")
    print(("  PASS  " if condition else "  FAIL  ") + label + (f"  [{detail}]" if detail else ""))


def make_reference(path: Path, fps: int = 30) -> dict:
    """Build a 6s clip with three deliberately different shots.

    shot 0 (0-2s):   a square sliding right          -> motion, static camera
    shot 1 (2-4s):   hard cut to a zooming circle    -> cut + zoom
    shot 2 (4-6s):   fade to a grid of bars          -> fade
    """
    w, h = 640, 360
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    total = fps * 6
    for i in range(total):
        t = i / fps
        frame = np.zeros((h, w, 3), np.uint8)
        if t < 2:
            frame[:] = (60, 40, 30)
            x = int(60 + (t / 2) * (w - 220))
            cv2.rectangle(frame, (x, 120), (x + 160, 240), (220, 190, 90), -1)
            cv2.putText(frame, "SLIDE", (x + 20, 190), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 2)
        elif t < 4:
            frame[:] = (25, 70, 90)
            r = int(20 + ((t - 2) / 2) * 130)
            cv2.circle(frame, (w // 2, h // 2), r, (90, 220, 220), -1)
        else:
            # fade in over the first 0.5s of the shot
            k = min(1.0, (t - 4) / 0.5)
            frame[:] = (int(20 * k), int(20 * k), int(20 * k))
            for n in range(6):
                x = 40 + n * 100
                cv2.rectangle(frame, (x, 80), (x + 60, 280), tuple(int(c * k) for c in (120, 200, 255)), -1)
        writer.write(frame)
    writer.release()
    return {"duration": 6.0, "fps": fps, "width": w, "height": h}


HAND_SPEC = {
    "title": "Recreation of the reference clip",
    "fps": 30,
    "duration": 6.0,
    "background": "#333333",
    "cues": [
        {
            "id": "panel",
            "type": "rect",
            "width": 4.0,
            "height": 2.4,
            "color": "#f2c14e",
            "fill_color": "#f2c14e",
            "fill_opacity": 0.85,
            "at": [-4.0, 0.0],
            "enter": {"t": 0.0, "dur": 0.6, "anim": "fade"},
            "exit": {"t": 2.0, "dur": 0.2, "anim": "appear"},
            "moves": [{"t": 0.2, "dur": 1.6, "to": [4.0, 0.0]}],
        },
        {
            "id": "panel-label",
            "type": "text",
            "text": "SLIDE",
            "scale": 0.9,
            "color": "#222222",
            "at": [-4.0, 0.0],
            "enter": {"t": 0.3, "dur": 0.4, "anim": "write"},
            "exit": {"t": 2.0, "dur": 0.2, "anim": "appear"},
            "moves": [{"t": 0.2, "dur": 1.6, "to": [4.0, 0.0]}],
        },
        {
            "id": "disc",
            "type": "circle",
            "radius": 0.4,
            "color": "#58c4dd",
            "fill_color": "#58c4dd",
            "fill_opacity": 1.0,
            "at": [0.0, 0.0],
            "enter": {"t": 2.0, "dur": 0.1, "anim": "appear"},
            "exit": {"t": 4.0, "dur": 0.3, "anim": "fade"},
            "moves": [{"t": 2.0, "dur": 2.0, "scale": 4.0}],
        },
        {
            "id": "axes",
            "type": "axes",
            "x_range": [-6, 6, 1],
            "y_range": [-3, 3, 1],
            "at": [0.0, 0.0],
            "enter": {"t": 4.2, "dur": 0.8, "anim": "draw"},
            "exit": {"t": 6.0, "dur": 0.0, "anim": "fade"},
        },
        {
            "id": "curve",
            "type": "curve",
            "formula": "sin(x)",
            "x_range": [-6, 6, 0.05],
            "color": "#ffff00",
            "stroke_width": 3,
            "enter": {"t": 4.8, "dur": 1.0, "anim": "draw"},
            "exit": {"t": 6.0, "dur": 0.0, "anim": "fade"},
        },
        {
            "id": "counter",
            "type": "number",
            "value": 42,
            "decimals": 0,
            "color": "#83c167",
            "scale": 1.2,
            "at": [0.0, -2.6],
            "enter": {"t": 5.0, "dur": 0.8, "anim": "count"},
            "exit": {"t": 6.0, "dur": 0.0, "anim": "fade"},
        },
    ],
    "camera": {"moves": [{"t": 2.0, "dur": 2.0, "scale": 1.4}]},
}


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="refstudio-selftest-"))
    ref = tmp / "reference_demo.mp4"
    expected = make_reference(ref)
    print(f"synthesised reference clip: {ref} ({ref.stat().st_size} bytes)")

    client = TestClient(app)

    # --- spec normaliser (unit level) -----------------------------------
    from app import spec as spec_mod

    normalized = spec_mod.normalize(HAND_SPEC)
    check(
        "normalize pulls a pre-entrance move to the entrance",
        normalized["cues"][1]["moves"][0]["t"] == 0.3,
        f"move t={normalized['cues'][1]['moves'][0]['t']}",
    )
    check("normalize leaves the input spec untouched",
          HAND_SPEC["cues"][1]["moves"][0]["t"] == 0.2)
    check("issues() reports what it changed",
          any("panel-label" in i for i in spec_mod.issues(HAND_SPEC)),
          str(spec_mod.issues(HAND_SPEC)))
    check("duration() reads the spec", abs(spec_mod.duration(HAND_SPEC) - 6.0) < 1e-9)

    # --- health ---------------------------------------------------------
    r = client.get("/api/health")
    check("GET /api/health", r.status_code == 200, r.json().get("ffmpeg", "?"))

    # --- upload ---------------------------------------------------------
    with ref.open("rb") as fh:
        r = client.post(
            "/api/videos",
            files={"files": (ref.name, io.BytesIO(fh.read()), "video/mp4")},
        )
    check("POST /api/videos", r.status_code == 200, str(r.status_code))
    video_id = r.json()["videos"][0]["id"]
    print(f"uploaded as {video_id}")

    r = client.post("/api/videos", files={"files": ("bad.txt", io.BytesIO(b"nope"), "text/plain")})
    check("rejects unsupported type", r.status_code == 415, str(r.status_code))

    # --- analysis -------------------------------------------------------
    r = client.post(f"/api/videos/{video_id}/analyze")
    check("POST /analyze", r.status_code == 200, str(r.status_code))
    if r.status_code != 200:
        print(r.text[:2000])
        return 1
    analysis = r.json()["analysis"]
    meta = analysis["meta"]
    check(
        "probe matches the synthesised clip",
        abs(meta["duration"] - expected["duration"]) < 0.25
        and meta["width"] == expected["width"]
        and meta["height"] == expected["height"],
        f"{meta['duration']}s {meta['width']}x{meta['height']} @ {meta['fps']}fps",
    )
    check("sampled frames", analysis["sampling"]["samples"] >= 20, str(analysis["sampling"]["samples"]))
    check(
        "detected the three planted shots",
        len(analysis["shots"]) >= 3,
        f"{len(analysis['shots'])} shots: {[s['transition'] for s in analysis['shots']]}",
    )
    kinds = {s["motion"]["kind"] for s in analysis["shots"]}
    check("noticed camera-ish motion", len(kinds - {"static"}) >= 1, str(sorted(kinds)))

    video_dir = Path(__file__).resolve().parent / "data" / "uploads" / video_id
    for artefact in ("contact_sheet.png", "shot_strip.png", "activity.png", "analysis.json"):
        path = video_dir / artefact
        check(f"artefact {artefact}", path.exists() and path.stat().st_size > 1000,
              f"{path.stat().st_size if path.exists() else 0} bytes")

    frames = list((video_dir / "frames").glob("*.jpg"))
    check("sampled frames written to disk", len(frames) >= 20, f"{len(frames)} jpgs")

    # --- brief ----------------------------------------------------------
    r = client.get(f"/api/videos/{video_id}/brief")
    check("GET /brief", r.status_code == 200, str(r.status_code))
    brief = r.text
    check("brief lists the shots", "## Shots" in brief and "| 0 |" in brief, f"{len(brief)} chars")
    check("brief includes a beat sheet", "self.wait(" in brief)

    # --- spec -----------------------------------------------------------
    r = client.post(f"/api/videos/{video_id}/spec/draft")
    check("POST /spec/draft", r.status_code == 200, str(r.status_code))
    draft = r.json()
    check("draft spec has one cue pair per shot", len(draft["cues"]) == 2 * len(analysis["shots"]),
          f"{len(draft['cues'])} cues")

    r = client.put(f"/api/videos/{video_id}/spec", content=json.dumps(HAND_SPEC))
    check("PUT /spec", r.status_code == 200, str(r.status_code))
    check("spec duration parsed", abs(r.json()["duration"] - 6.0) < 0.01, str(r.json().get("duration")))

    r = client.put(f"/api/videos/{video_id}/spec", content="{not json")
    check("PUT /spec rejects bad JSON", r.status_code == 400, str(r.status_code))

    # --- preview --------------------------------------------------------
    r = client.post(f"/api/videos/{video_id}/preview")
    check("POST /preview", r.status_code == 200, str(r.status_code))
    if r.status_code != 200:
        print(r.text[:2000])
        return 1
    stats = r.json()
    check("preview frame count", stats["frames"] == 180, f"{stats['frames']} frames @ {stats['fps']}fps")
    preview = video_dir / "preview.mp4"
    check("preview.mp4 written", preview.exists() and preview.stat().st_size > 20000,
          f"{preview.stat().st_size} bytes")

    cap = cv2.VideoCapture(str(preview))
    got = 0
    frames_at = {}
    want = {0: "first", 15: "t=0.5s", 45: "t=1.5s", 75: "t=2.5s", 90: "t=3s", 179: "last"}
    while True:
        ok_read, frame = cap.read()
        if not ok_read:
            break
        if got in want:
            frames_at[want[got]] = frame.copy()
        got += 1
    cap.release()
    check("preview decodes back to the right frame count", got == 180, str(got))
    for key in want.values():
        check(f"captured the {key} frame", key in frames_at)

    bg = np.array([0x33, 0x33, 0x33], np.uint8)

    def non_bg_fraction(frame: np.ndarray) -> float:
        return float(np.mean(np.max(cv2.absdiff(frame, bg), axis=2) > 24))

    first_frac = non_bg_fraction(frames_at["first"])
    last_frac = non_bg_fraction(frames_at["last"])
    check(
        "first frame is empty background (nothing has entered yet)",
        first_frac < 0.01,
        f"{first_frac * 100:.2f}% non-background",
    )
    check(
        "last frame carries the axes + curve + counter",
        last_frac > 0.02 and last_frac > first_frac * 3,
        f"{last_frac * 100:.2f}% non-background",
    )

    # The panel cue slides from x=-4 to x=4 between t=0.2 and t=1.8, so its
    # yellow mass must move right. This exercises the "moves" logic end to end.
    def yellow_centroid_x(frame: np.ndarray) -> float:
        b, g, r = cv2.split(frame.astype(np.float32))
        mask = (r > 150) & (g > 140) & (b < 120)
        if not mask.any():
            return float("nan")
        ys, xs = np.nonzero(mask)
        return float(xs.mean())

    early, late = yellow_centroid_x(frames_at["t=0.5s"]), yellow_centroid_x(frames_at["t=1.5s"])
    check("panel is yellow on screen at t=0.5s", not np.isnan(early), f"centroid x={early:.0f}px")
    check(
        "panel slid right by t=1.5s (the move cue ran)",
        not np.isnan(late) and late > early + 60,
        f"centroid {early:.0f}px -> {late:.0f}px",
    )

    def cyan_fraction(frame: np.ndarray) -> float:
        b, g, r_ = cv2.split(frame.astype(np.float32))
        return float(np.mean((b > 150) & (g > 150) & (r_ < 150)))

    cyan_late = cyan_fraction(frames_at["t=3s"])
    cyan_early = cyan_fraction(frames_at["t=0.5s"])
    check("no cyan at t=0.5s (the disc has not entered)", cyan_early < 0.001,
          f"{cyan_early * 100:.3f}% cyan")
    check("the disc is on screen and has grown by t=3s", cyan_late > 0.01,
          f"{cyan_late * 100:.2f}% cyan")
    cyan_mid = cyan_fraction(frames_at["t=2.5s"])
    check(
        "the disc grows between t=2.5s and t=3s (the scale move ran)",
        cyan_late > cyan_mid > 0.002,
        f"{cyan_mid * 100:.2f}% -> {cyan_late * 100:.2f}% cyan",
    )

    r = client.get(f"/api/videos/{video_id}/preview.mp4")
    check("GET /preview.mp4", r.status_code == 200, str(r.status_code))

    # --- scene ----------------------------------------------------------
    r = client.post(f"/api/videos/{video_id}/scene")
    check("POST /scene", r.status_code == 200, str(r.status_code))
    if r.status_code != 200:
        print(r.text[:2000])
        return 1
    data = r.json()
    scene_file = Path(data["path"])
    check("scene file written under scenes/", scene_file.exists() and scene_file.parent == SCENE_DIR,
          str(scene_file))
    py_compile.compile(str(scene_file), doraise=True)
    check("generated scene compiles", True)
    source = data["source"]
    for needle in ("class ", "def construct(self):", "Rectangle(", "Circle(", "Axes(",
                   "FunctionGraph(", "DecimalNumber(", "Write(", "ShowCreation(",
                   "ChangeDecimalToValue(", "FadeIn(", "FadeOut(", ".animate.move_to(",
                   ".animate.scale(", "self.camera.frame.animate"):
        check(f"scene mentions {needle!r}", needle in source)
    check("scene has the manimgl import", source.startswith("from manimlib import *"))
    check("class name is readable (no clip id in it)", "class ReferenceDemoScene(Scene):" in source)
    check("zero-length exits use self.remove, not a 0s animation",
          "self.remove(" in source and "run_time=0)" not in source)
    check("a count cue starts at 0 and animates to its value",
          "DecimalNumber(0," in source and "ChangeDecimalToValue(counter, 42)" in source)
    check("camera hint carries the scale but no no-op shift",
          ".scale(1.4)" in source and "self.camera.frame.animate.shift" not in source)
    # panel and panel_label both carry a move; the label's starts *before* its
    # own entrance, which used to be dropped on the floor.
    check("both slide cues keep their move (nothing dropped)",
          source.count(".animate.move_to(") == 2,
          f"{source.count('.animate.move_to(')} moves emitted")
    check("the normaliser flags the move it had to pull forward",
          "adjusted:" in source and "Timing notes" in source)

    r = client.get(f"/api/videos/{video_id}/scene.py")
    check("GET /scene.py", r.status_code == 200 and r.text.startswith("from manimlib import *"),
          str(r.status_code))

    # --- compare --------------------------------------------------------
    r = client.post(f"/api/videos/{video_id}/compare")
    check("POST /compare", r.status_code == 200, str(r.status_code))
    if r.status_code != 200:
        print(r.text[:2000])
    else:
        cmp_file = video_dir / "compare.mp4"
        cap = cv2.VideoCapture(str(cmp_file))
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        cap.release()
        check("compare.mp4 is two 854px panels side by side", width == 1708, f"width={width}")

    # --- screening room -------------------------------------------------
    r = client.get("/watch")
    check("GET /watch renders the screening room", r.status_code == 200 and "Screening Room" in r.text)
    check("watch page lists the recreated clip", "reference_demo.mp4" in r.text)
    check("watch page embeds the preview player", "/api/videos/%s/preview.mp4" % video_id in r.text)
    check("watch page embeds the compare player", "/api/videos/%s/compare.mp4" % video_id in r.text)
    check("watch page links the scene download", "Download manimgl scene" in r.text)

    # --- created studio (vault) ----------------------------------------
    r = client.post(f"/api/videos/{video_id}/publish")
    check("POST /publish copies preview+compare into the vault",
          r.status_code == 200 and len(r.json()["videos"]) == 2,
          f"{len(r.json().get('videos', []))} published")
    published_ids = [v["id"] for v in r.json()["videos"]]

    with ref.open("rb") as fh:
        r = client.post("/api/created", files={"files": ("my_render.mp4", io.BytesIO(fh.read()), "video/mp4")})
    check("POST /api/created accepts a finished video", r.status_code == 200, str(r.status_code))
    created_id = r.json()["videos"][0]["id"]

    r = client.get("/api/created")
    ids = [v["id"] for v in r.json()["videos"]]
    check("vault lists published + uploaded videos",
          created_id in ids and all(p in ids for p in published_ids),
          f"{len(ids)} entries")

    r = client.get(f"/created-media/{created_id}/my_render.mp4")
    check("created-media streams the video", r.status_code == 200 and len(r.content) > 1000,
          f"{len(r.content)} bytes")

    r = client.get("/created")
    check("GET /created renders the vault page",
          r.status_code == 200 and "Created" in r.text and "my_render.mp4" in r.text)

    r = client.delete(f"/api/created/{created_id}")
    check("DELETE /api/created removes it", r.status_code == 200)
    r = client.get("/api/created")
    check("vault no longer lists the deleted video",
          created_id not in [v["id"] for v in r.json()["videos"]])
    for p in published_ids:
        client.delete(f"/api/created/{p}")

    # --- frames + media -------------------------------------------------
    r = client.get(f"/api/videos/{video_id}/frames")
    check("GET /frames", r.status_code == 200 and len(r.json()["frames"]) >= 20,
          f"{len(r.json().get('frames', []))} frames")
    r = client.get(f"/media/{video_id}/contact_sheet.png")
    check("GET /media contact sheet", r.status_code == 200, str(r.status_code))
    r = client.get(f"/media/{video_id}/../../config.py")
    check("media route blocks path traversal", r.status_code in (400, 404), str(r.status_code))

    # --- index page -----------------------------------------------------
    r = client.get("/")
    check("GET / renders the page", r.status_code == 200 and "Reference Studio" in r.text)

    # --- list + delete --------------------------------------------------
    r = client.get("/api/videos")
    check("GET /api/videos lists the clip", any(v["id"] == video_id for v in r.json()["videos"]))
    r = client.delete(f"/api/videos/{video_id}")
    check("DELETE /api/videos", r.status_code == 200 and not video_dir.exists())
    scene_file.unlink(missing_ok=True)

    print()
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("failures:")
        for f in FAIL:
            print("  - " + f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
