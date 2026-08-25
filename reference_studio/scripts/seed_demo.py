#!/usr/bin/env python3
"""Seed the running studio with a demo clip so there is something to look at.

Synthesises a short reference video with three obvious shots, uploads it, then
runs the whole pipeline. Talks plain HTTP, so it needs no extra dependencies.

    python reference_studio/scripts/seed_demo.py [--url http://localhost:8000]
"""

from __future__ import annotations

import json
import sys
import tempfile
import urllib.request
import uuid
from pathlib import Path

import cv2
import numpy as np

STUDIO_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_DIR))

from selftest import HAND_SPEC, make_reference  # noqa: E402


def post(url: str, data: bytes | None = None, content_type: str | None = None):
    req = urllib.request.Request(url, data=data or b"", method="POST")
    if content_type:
        req.add_header("Content-Type", content_type)
    with urllib.request.urlopen(req) as res:
        return json.loads(res.read().decode())


def put(url: str, payload: dict):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="PUT",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as res:
        return json.loads(res.read().decode())


def multipart(field: str, filename: str, blob: bytes) -> tuple[bytes, str]:
    boundary = f"----seeddemo{uuid.uuid4().hex}"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
        f"Content-Type: video/mp4\r\n\r\n"
    ).encode() + blob + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def main() -> int:
    url = "http://localhost:8000"
    if "--url" in sys.argv:
        url = sys.argv[sys.argv.index("--url") + 1]
    tmp = Path(tempfile.mkdtemp(prefix="refstudio-demo-"))
    clip = tmp / "reference_demo.mp4"
    make_reference(clip)
    print(f"synthesised {clip} ({clip.stat().st_size} bytes)")

    body, ctype = multipart("files", clip.name, clip.read_bytes())
    video_id = post(f"{url}/api/videos", body, ctype)["videos"][0]["id"]
    print(f"uploaded -> {video_id}")

    analysis = post(f"{url}/api/videos/{video_id}/analyze")["analysis"]
    print(f"analysed -> {len(analysis['shots'])} shots, {analysis['sampling']['samples']} frames")

    draft = post(f"{url}/api/videos/{video_id}/spec/draft")
    print(f"draft spec -> {len(draft['cues'])} cues")

    put(f"{url}/api/videos/{video_id}/spec", HAND_SPEC)
    print("saved the hand-written demo spec")

    stats = post(f"{url}/api/videos/{video_id}/preview")
    print(f"preview -> {stats['frames']} frames, {stats['elapsed_seconds']}s")

    scene = post(f"{url}/api/videos/{video_id}/scene")
    print(f"scene -> {scene['path']}")

    post(f"{url}/api/videos/{video_id}/compare")
    print("comparison built")

    print(f"\nopen {url} and pick {clip.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
