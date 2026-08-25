"""Contact sheets and shot strips, so a clip can be read at a glance."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .analyze import Sample, Shot

CELL_PAD = 6
LABEL_H = 20


def _stamp(img: np.ndarray, text: str, org=(6, 14), scale=0.45, color=(255, 255, 255)) -> None:
    """White text with a dark outline so it survives any background."""
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def contact_sheet(
    samples: list[Sample],
    out_path: Path,
    cols: int = 6,
    cell_w: int = 240,
) -> Path:
    """Grid of every sampled frame with timecodes burned in."""
    cells = []
    base = out_path.parent  # the video directory
    for s in samples:
        img = cv2.imread(str(base / s.path))
        if img is None:
            continue
        h = max(1, int(round(img.shape[0] * cell_w / img.shape[1])))
        img = cv2.resize(img, (cell_w, h), interpolation=cv2.INTER_AREA)
        _stamp(img, f"{s.t:6.2f}s  f{s.index}")
        cells.append(img)
    if not cells:
        raise ValueError("no frames available for the contact sheet")

    rows = int(np.ceil(len(cells) / cols))
    cell_h = max(c.shape[0] for c in cells)
    sheet = np.zeros(
        (rows * (cell_h + CELL_PAD) + CELL_PAD, cols * (cell_w + CELL_PAD) + CELL_PAD, 3),
        np.uint8,
    )
    sheet[:] = 24
    for i, cell in enumerate(cells):
        r, c = divmod(i, cols)
        y = CELL_PAD + r * (cell_h + CELL_PAD)
        x = CELL_PAD + c * (cell_w + CELL_PAD)
        pad = (cell_h - cell.shape[0]) // 2
        sheet[y + pad : y + pad + cell.shape[0], x : x + cell_w] = cell
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), sheet)
    return out_path


def shot_strip(shots: list[Shot], video_dir: Path, out_path: Path, cell_w: int = 300) -> Path:
    """One labelled thumbnail per shot."""
    cells = []
    for shot in shots:
        img = cv2.imread(str(video_dir / shot.thumb))
        if img is None:
            continue
        h = max(1, int(round(img.shape[0] * cell_w / img.shape[1])))
        img = cv2.resize(img, (cell_w, h), interpolation=cv2.INTER_AREA)
        img = cv2.copyMakeBorder(img, 0, LABEL_H * 2, 0, 0, cv2.BORDER_CONSTANT, value=(16, 16, 16))
        _stamp(img, f"#{shot.index}  {shot.t0:.2f}s - {shot.t1:.2f}s  ({shot.t1 - shot.t0:.2f}s)", (6, 15), 0.5)
        _stamp(
            img,
            f"{shot.transition} | {shot.motion['kind']} | bright {shot.brightness:.2f}",
            (6, 15 + LABEL_H),
            0.45,
            (200, 220, 255),
        )
        cells.append(img)
    if not cells:
        raise ValueError("no shots to draw")

    cell_h = max(c.shape[0] for c in cells)
    width = sum(c.shape[1] for c in cells) + CELL_PAD * (len(cells) + 1)
    strip = np.zeros((cell_h + CELL_PAD * 2, width, 3), np.uint8)
    strip[:] = 24
    x = CELL_PAD
    for cell in cells:
        strip[CELL_PAD : CELL_PAD + cell.shape[0], x : x + cell.shape[1]] = cell
        x += cell.shape[1] + CELL_PAD
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), strip)
    return out_path


def activity_graph(activity: list[dict], out_path: Path, width: int = 1200, height: int = 160) -> Path:
    """Timeline of inter-frame difference (motion) and brightness."""
    canvas = np.zeros((height, width, 3), np.uint8)
    canvas[:] = 20
    if len(activity) < 2:
        cv2.imwrite(str(out_path), canvas)
        return out_path
    ts = np.array([a["t"] for a in activity], float)
    diffs = np.array([a["diff"] for a in activity], float)
    bright = np.array([a["brightness"] for a in activity], float)
    xs = ((ts - ts.min()) / max(ts.max() - ts.min(), 1e-6) * (width - 20) + 10).astype(int)
    d_max = max(float(diffs.max()), 1.0)
    dy = (height - 12 - diffs / d_max * (height - 28)).astype(int)
    by = (height - 12 - bright * (height - 28)).astype(int)
    for i in range(1, len(xs)):
        cv2.line(canvas, (xs[i - 1], dy[i - 1]), (xs[i], dy[i]), (90, 200, 255), 2, cv2.LINE_AA)
        cv2.line(canvas, (xs[i - 1], by[i - 1]), (xs[i], by[i]), (140, 140, 150), 1, cv2.LINE_AA)
    _stamp(canvas, f"motion (peak {d_max:.1f})  -  brightness", (8, 14), 0.42)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), canvas)
    return out_path
