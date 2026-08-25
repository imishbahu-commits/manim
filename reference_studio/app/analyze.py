"""Video analysis: what the reference clip actually does, shot by shot.

The output is meant to be read by a human (or by me) before hand-writing a
ManimGL scene: timecodes, shot boundaries, camera motion, palette, brightness.
It deliberately makes no attempt to auto-generate a scene -- the fidelity you
get from reading this and writing real manimlib code beats anything inferred.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path

import cv2
import numpy as np

from .config import FRAME_HEIGHT, FRAME_WIDTH

# Below this correlation between neighbouring samples we call it a shot change.
CUT_CORRELATION = 0.86
# Samples shorter than this get merged into the previous shot.
MIN_SHOT_SECONDS = 0.35
# Size the analysis runs at. Small is plenty for histograms and optical flow.
ANALYSIS_WIDTH = 320
# Size the display thumbnails are written at.
THUMB_WIDTH = 480


@dataclass
class Sample:
    """One sampled frame: where it came from and what we measured."""

    index: int  # frame index in the source video
    t: float  # seconds
    path: str  # jpg path, relative to the video directory
    small: np.ndarray = field(repr=False, default=None)  # BGR at ANALYSIS_WIDTH
    brightness: float = 0.0
    diff: float = 0.0  # mean abs diff vs previous sample, 0..255
    correlation: float = 1.0  # HSV histogram correlation vs previous sample
    palette: list[str] = field(default_factory=list)
    motion: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """JSON-safe view: the decoded `small` frame stays out of it."""
        return {
            "index": self.index,
            "t": self.t,
            "path": self.path,
            "brightness": self.brightness,
            "diff": self.diff,
            "correlation": self.correlation,
            "palette": self.palette,
            "motion": self.motion,
        }


@dataclass
class Shot:
    index: int
    t0: float
    t1: float
    transition: str  # how this shot starts: cut | fade | dissolve
    thumb: str
    palette: list[str] = field(default_factory=list)
    motion: dict = field(default_factory=dict)
    brightness: float = 0.0


def probe(video_path: Path) -> dict:
    """Cheap metadata via OpenCV (no ffprobe in every environment)."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"OpenCV could not open {video_path}")
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS)) or 30.0
        count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    finally:
        cap.release()
    return {
        "fps": round(fps, 4),
        "frame_count": count,
        "duration": round(count / fps, 4) if fps else 0.0,
        "width": width,
        "height": height,
        "size_bytes": video_path.stat().st_size,
    }


def _hist(frame_bgr: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [16, 8], [0, 180, 0, 256])
    cv2.normalize(hist, hist)
    return hist


def _palette(frame_bgr: np.ndarray, k: int = 5) -> list[str]:
    """Dominant colours, most-populous first, as #rrggbb strings."""
    img = cv2.resize(frame_bgr, (48, 27)).reshape(-1, 3).astype(np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 12, 1.0)
    _, labels, centers = cv2.kmeans(
        img, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS
    )
    counts = np.bincount(labels.flatten(), minlength=k)
    order = np.argsort(-counts)
    out = []
    for i in order:
        if counts[i] == 0:
            continue
        b, g, r = centers[i]
        out.append(f"#{int(r):02x}{int(g):02x}{int(b):02x}")
    return out


def _estimate_motion(prev_gray: np.ndarray, gray: np.ndarray) -> dict:
    """Similarity transform between two frames, in manim units where it matters.

    Returns translation in manim coordinates (so it maps straight onto a
    `self.camera.frame.animate.shift(...)` call), plus scale and rotation.
    """
    h, w = prev_gray.shape
    pts0 = cv2.goodFeaturesToTrack(prev_gray, maxCorners=200, qualityLevel=0.01, minDistance=6)
    if pts0 is None or len(pts0) < 12:
        return {"kind": "unknown", "samples": 0}
    pts1, status, _ = cv2.calcOpticalFlowPyrLK(prev_gray, gray, pts0, None)
    good = status.ravel() == 1
    a, b = pts0[good].reshape(-1, 2), pts1[good].reshape(-1, 2)
    if len(a) < 12:
        return {"kind": "unknown", "samples": int(good.sum())}
    m, _inliers = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC)
    if m is None:
        return {"kind": "unknown", "samples": len(a)}
    tx, ty = float(m[0, 2]), float(m[1, 2])
    scale = float(np.hypot(m[0, 0], m[1, 0]))
    rotation = float(np.degrees(np.arctan2(m[1, 0], m[0, 0])))

    # Pixels -> manim units: the source frame spans FRAME_WIDTH horizontally.
    dx_manim = -tx / w * FRAME_WIDTH  # content moving right == camera moving left
    dy_manim = ty / h * FRAME_HEIGHT

    kind = "static"
    if abs(dx_manim) > 0.35 and abs(dx_manim) >= abs(dy_manim):
        kind = "pan-x"
    elif abs(dy_manim) > 0.35:
        kind = "pan-y"
    if abs(scale - 1.0) > 0.02:
        kind = "zoom-in" if scale > 1 else "zoom-out"
    if abs(rotation) > 1.5:
        kind = "rotate"
    return {
        "kind": kind,
        "dx": round(dx_manim, 4),
        "dy": round(dy_manim, 4),
        "scale": round(scale, 5),
        "rotation_deg": round(rotation, 3),
        "samples": len(a),
    }


def sample_frames(
    video_path: Path,
    out_dir: Path,
    target_frames: int = 110,
    max_fps: float = 12.0,
    min_fps: float = 1.5,
) -> list[Sample]:
    """Decode the clip and keep a spread of frames plus per-frame measurements."""
    meta = probe(video_path)
    duration = meta["duration"] or 0.0
    fps = meta["fps"]
    # Aim for target_frames spread across the clip, clamped to sane rates.
    sample_fps = min(max_fps, max(min_fps, target_frames / max(duration, 1e-6)))
    stride = max(1, int(round(fps / sample_fps)))
    thumb_dir = out_dir / "frames"
    thumb_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"OpenCV could not open {video_path}")

    samples: list[Sample] = []
    prev_small: np.ndarray | None = None
    prev_gray: np.ndarray | None = None
    prev_hist: np.ndarray | None = None
    index = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if index % stride == 0:
                t = index / fps
                h_px = max(1, int(round(frame.shape[0] * ANALYSIS_WIDTH / max(frame.shape[1], 1))))
                small = cv2.resize(frame, (ANALYSIS_WIDTH, h_px), interpolation=cv2.INTER_AREA)
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                hist = _hist(small)

                if prev_small is None:
                    diff, correlation, motion = 0.0, 1.0, {"kind": "start"}
                else:
                    diff = float(np.mean(cv2.absdiff(gray, cv2.cvtColor(prev_small, cv2.COLOR_BGR2GRAY))))
                    correlation = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL))
                    motion = _estimate_motion(prev_gray, gray)

                thumb_w = THUMB_WIDTH
                thumb_h = max(1, int(round(frame.shape[0] * thumb_w / max(frame.shape[1], 1))))
                thumb = cv2.resize(frame, (thumb_w, thumb_h), interpolation=cv2.INTER_AREA)
                rel = f"frames/{index:06d}.jpg"
                cv2.imwrite(str(out_dir / rel), thumb, [cv2.IMWRITE_JPEG_QUALITY, 82])

                samples.append(
                    Sample(
                        index=index,
                        t=round(t, 4),
                        path=rel,
                        small=small,
                        brightness=round(float(np.mean(gray)) / 255.0, 4),
                        diff=round(diff, 3),
                        correlation=round(correlation, 4),
                        palette=_palette(small),
                        motion=motion,
                    )
                )
                prev_small, prev_gray, prev_hist = small, gray, hist
            index += 1
    finally:
        cap.release()

    if not samples:
        raise ValueError("no frames decoded -- is the file a readable video?")
    # Keep the true end time even if the last sampled frame is short of it.
    samples[-1].t = round(max(samples[-1].t, duration), 4) if duration else samples[-1].t
    return samples


def _transition(samples: list[Sample], i: int) -> str:
    """How does the shot starting at samples[i] begin?"""
    if i == 0:
        return "start"
    window = samples[max(0, i - 2) : i + 1]
    brightnesses = [s.brightness for s in window]
    # A dip to near-black right at the boundary reads as a fade.
    if min(brightnesses) < 0.06 and samples[i - 1].brightness < 0.12:
        return "fade"
    # Several moderately-different samples in a row read as a dissolve.
    if len(window) >= 3 and all(0.05 < s.diff < 22 for s in window[1:]):
        return "dissolve"
    return "cut"


def _merge_short_shots(samples: list[Sample], shots: list[Shot]) -> list[Shot]:
    merged: list[Shot] = []
    for shot in shots:
        if merged and (shot.t1 - shot.t0) < MIN_SHOT_SECONDS and merged[-1].transition != "fade":
            merged[-1].t1 = shot.t1
            continue
        merged.append(shot)
    return merged


def detect_shots(samples: list[Sample]) -> list[Shot]:
    """Group samples into shots at histogram discontinuities."""
    boundaries = [0]
    for i, s in enumerate(samples):
        if i > 0 and s.correlation < CUT_CORRELATION and s.diff > 4.0:
            boundaries.append(i)

    shots: list[Shot] = []
    for n, start in enumerate(boundaries):
        end = boundaries[n + 1] - 1 if n + 1 < len(boundaries) else len(samples) - 1
        window = samples[start : end + 1]
        t0 = window[0].t
        t1 = window[-1].t
        # Motion: average the per-sample estimates, weighting by confidence.
        moves = [s.motion for s in window if s.motion.get("kind") not in (None, "start", "unknown")]
        if moves:
            dx = float(np.mean([m["dx"] for m in moves]))
            dy = float(np.mean([m["dy"] for m in moves]))
            scale = float(np.mean([m["scale"] for m in moves]))
            kinds = [m["kind"] for m in moves]
            kind = max(set(kinds), key=kinds.count)
            if abs(dx) < 0.05 and abs(dy) < 0.05 and abs(scale - 1) < 0.005:
                kind = "static"
        else:
            dx = dy = 0.0
            scale = 1.0
            kind = "static"
        shots.append(
            Shot(
                index=len(shots),
                t0=round(t0, 3),
                t1=round(t1, 3),
                transition=_transition(samples, start),
                thumb=window[0].path,
                palette=_top_palette([p for s in window for p in s.palette]),
                motion={
                    "kind": kind,
                    "dx_per_sample": round(dx, 4),
                    "dy_per_sample": round(dy, 4),
                    "scale_per_sample": round(scale, 5),
                },
                brightness=round(float(np.mean([s.brightness for s in window])), 4),
            )
        )
    return _merge_short_shots(samples, shots)


def _top_palette(colors: list[str], k: int = 6) -> list[str]:
    counts: dict[str, int] = {}
    for c in colors:
        counts[c] = counts.get(c, 0) + 1
    return [c for c, _ in sorted(counts.items(), key=lambda kv: -kv[1])[:k]]


def analyze(
    video_path: Path, video_dir: Path, target_frames: int = 110
) -> tuple[dict, list[Sample]]:
    """Run the whole analysis.

    Returns the JSON-serialisable result plus the in-memory samples, so callers
    can go straight on to drawing a contact sheet without re-decoding.
    """
    meta = probe(video_path)
    samples = sample_frames(video_path, video_dir, target_frames=target_frames)
    shots = detect_shots(samples)

    activity = [
        {"t": s.t, "diff": s.diff, "brightness": s.brightness, "correlation": s.correlation}
        for s in samples
    ]
    motion_kinds: dict[str, int] = {}
    for shot in shots:
        kind = shot.motion["kind"]
        motion_kinds[kind] = motion_kinds.get(kind, 0) + 1

    result = {
        "meta": meta,
        "sampling": {
            "samples": len(samples),
            "stride_frames": max(1, int(round(meta["fps"] / (len(samples) / max(meta["duration"], 1e-6))))),
        },
        "shots": [asdict(s) for s in shots],
        "activity": activity,
        "palette": _top_palette([p for s in samples for p in s.palette], k=8),
        "motion_kinds": motion_kinds,
    }
    return result, samples


def write_analysis(video_dir: Path, result: dict) -> Path:
    path = video_dir / "analysis.json"
    path.write_text(json.dumps(result, indent=2))
    return path


def load_analysis(video_dir: Path) -> dict | None:
    path = video_dir / "analysis.json"
    if not path.exists():
        return None
    return json.loads(path.read_text())
