"""Paths and small shared constants for Reference Studio."""

from __future__ import annotations

import os
from pathlib import Path

# reference_studio/
STUDIO_ROOT = Path(__file__).resolve().parent.parent
# The manim checkout this studio is vendored into.
REPO_ROOT = STUDIO_ROOT.parent

APP_DIR = STUDIO_ROOT / "app"
STATIC_DIR = APP_DIR / "static"
TEMPLATE_DIR = APP_DIR / "templates"

DATA_DIR = STUDIO_ROOT / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
# The Created studio: a plain vault of finished videos to watch. Distinct from
# uploads (reference clips) -- nothing here is analysed or recreated.
CREATED_DIR = DATA_DIR / "created"
# Generated .py scenes land here; they are plain manimgl files you can run.
SCENE_DIR = STUDIO_ROOT / "scenes"

for _d in (DATA_DIR, UPLOAD_DIR, CREATED_DIR, SCENE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

ALLOWED_SUFFIXES = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v", ".gif"}
MAX_UPLOAD_BYTES = int(os.environ.get("REF_STUDIO_MAX_MB", "1024")) * 1024 * 1024

# ManimGL's frame, so the preview and the generated scene agree on geometry.
# Mirrors manimlib/default_config.yml: frame_height 8.0 at 1920x1080.
FRAME_HEIGHT = 8.0
FRAME_WIDTH = FRAME_HEIGHT * (1920 / 1080)
MANIM_BACKGROUND = "#333333"  # manimlib default_config.yml -> camera.background_color

# Default render size for the in-browser approximation. Small on purpose: this
# is a timing/layout preview, not the deliverable.
PREVIEW_SIZE = (854, 480)
PREVIEW_FPS = 30


def video_dir(video_id: str) -> Path:
    d = UPLOAD_DIR / video_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def scene_path(video_id: str, slug: str) -> Path:
    return SCENE_DIR / f"{slug}.py"
