"""ffmpeg access.

There is no system ffmpeg in every environment, so we prefer one on PATH and
fall back to the static build bundled with imageio-ffmpeg.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Iterable, Sequence


def ffmpeg_exe() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def run(args: Sequence[str], timeout: int = 600) -> subprocess.CompletedProcess:
    """Run ffmpeg with the given args (args[0] is the first ffmpeg argument)."""
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostdin", "-y", *args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def encode_frames(
    frames: Iterable["object"],
    size: tuple[int, int],
    fps: int,
    out_path: Path,
    crf: int = 23,
) -> Path:
    """Pipe raw RGB24 frames into ffmpeg and write an H.264 mp4.

    `frames` yields numpy uint8 arrays of shape (h, w, 3) in RGB order.
    """
    import numpy as np

    w, h = size
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_exe(),
        "-hide_banner",
        "-nostdin",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{w}x{h}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
        str(out_path),
    ]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    written = 0
    try:
        for frame in frames:
            arr = np.ascontiguousarray(frame, dtype=np.uint8)
            if arr.shape != (h, w, 3):
                raise ValueError(f"frame shape {arr.shape} != {(h, w, 3)}")
            proc.stdin.write(arr.tobytes())
            written += 1
    finally:
        proc.stdin.close()
        err = proc.stderr.read().decode("utf-8", "replace")
        proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({written} frames):\n{err[-2000:]}")
    if written == 0:
        raise RuntimeError("no frames produced")
    return out_path
