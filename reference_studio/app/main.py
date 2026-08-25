"""Reference Studio -- upload reference videos, analyse them, recreate them.

Run it with:

    reference_studio/scripts/run.sh

or directly:

    uvicorn app.main:app --host 0.0.0.0 --port 8000   (from reference_studio/)
"""

from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import analyze as analyzer
from . import brief as brief_mod
from . import draft_spec as draft_mod
from . import ffmpeg_tool
from . import preview as preview_mod
from . import spec_to_manim
from . import storyboard
from .config import (
    ALLOWED_SUFFIXES,
    CREATED_DIR,
    DATA_DIR,
    MAX_UPLOAD_BYTES,
    PREVIEW_FPS,
    PREVIEW_SIZE,
    SCENE_DIR,
    STATIC_DIR,
    TEMPLATE_DIR,
    UPLOAD_DIR,
)

app = FastAPI(title="Reference Studio", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))


# --------------------------------------------------------------------------
# records
# --------------------------------------------------------------------------

def _slug(name: str) -> str:
    slug = re.sub(r"[^0-9a-zA-Z]+", "_", Path(name).stem).strip("_").lower()
    return slug[:40] or "clip"


def _video_dir_or_404(video_id: str) -> Path:
    """Resolve a video directory, refusing anything that escapes the data dir."""
    candidate = (UPLOAD_DIR / video_id).resolve()
    if not str(candidate).startswith(str(UPLOAD_DIR.resolve())):
        raise HTTPException(400, "bad video id")
    if not candidate.is_dir():
        raise HTTPException(404, f"no such video: {video_id}")
    return candidate


def _record_path(video_dir: Path) -> Path:
    return video_dir / "record.json"


def _read_record(video_dir: Path) -> dict:
    path = _record_path(video_dir)
    if not path.exists():
        raise HTTPException(404, "record.json missing -- re-upload the clip")
    return json.loads(path.read_text())


def _write_record(video_dir: Path, record: dict) -> dict:
    record["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _record_path(video_dir).write_text(json.dumps(record, indent=2))
    return record


def _source_path(video_dir: Path, record: dict) -> Path:
    return video_dir / record["source_name"]


def _list_records() -> list[dict]:
    records = []
    for d in sorted(UPLOAD_DIR.iterdir()):
        if not d.is_dir():
            continue
        try:
            rec = json.loads((d / "record.json").read_text())
        except Exception:
            continue
        rec["has_analysis"] = (d / "analysis.json").exists()
        rec["has_spec"] = (d / "spec.json").exists()
        rec["has_preview"] = (d / "preview.mp4").exists()
        rec["has_compare"] = (d / "compare.mp4").exists()
        records.append(rec)
    records.sort(key=lambda r: r.get("uploaded_at", ""), reverse=True)
    return records


# --------------------------------------------------------------------------
# pages
# --------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "videos": _list_records(),
            "max_mb": MAX_UPLOAD_BYTES // (1024 * 1024),
            "allowed": ", ".join(sorted(ALLOWED_SUFFIXES)),
        },
    )


@app.get("/watch", response_class=HTMLResponse)
def watch(request: Request):
    """Screening room: every clip that has a rendered recreation, ready to play."""
    screenings = []
    for rec in _list_records():
        video_dir = UPLOAD_DIR / rec["id"]
        if not (video_dir / "preview.mp4").exists():
            continue
        spec_title = rec["filename"]
        spec_path = video_dir / "spec.json"
        if spec_path.exists():
            try:
                spec_title = json.loads(spec_path.read_text()).get("title", rec["filename"])
            except Exception:
                pass
        screenings.append(
            {
                "id": rec["id"],
                "filename": rec["filename"],
                "source_name": rec["source_name"],
                "spec_title": spec_title,
                "has_compare": (video_dir / "compare.mp4").exists(),
                "scene_slug": rec.get("scene_slug"),
            }
        )
    return templates.TemplateResponse(request, "watch.html", {"screenings": screenings})


# --------------------------------------------------------------------------
# Created studio: a plain vault of finished videos to watch
# --------------------------------------------------------------------------

def _created_dir_or_404(created_id: str) -> Path:
    candidate = (CREATED_DIR / created_id).resolve()
    if not str(candidate).startswith(str(CREATED_DIR.resolve())):
        raise HTTPException(400, "bad id")
    if not candidate.is_dir():
        raise HTTPException(404, f"no such created video: {created_id}")
    return candidate


def _list_created() -> list[dict]:
    entries = []
    for d in sorted(CREATED_DIR.iterdir()):
        if not d.is_dir():
            continue
        try:
            rec = json.loads((d / "record.json").read_text())
        except Exception:
            continue
        entries.append(rec)
    entries.sort(key=lambda r: r.get("uploaded_at", ""), reverse=True)
    return entries


@app.get("/created", response_class=HTMLResponse)
def created(request: Request):
    return templates.TemplateResponse(request, "created.html", {"entries": _list_created()})


@app.get("/api/created")
def list_created():
    return {"videos": _list_created()}


@app.post("/api/created")
async def upload_created(files: list[UploadFile] = File(...), origin: str = "upload"):
    if not files:
        raise HTTPException(400, "no files in the request")
    created_list = []
    for upload in files:
        name = Path(upload.filename or "created.mp4").name
        suffix = Path(name).suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise HTTPException(415, f"{name}: unsupported type {suffix or '(none)'}")
        created_id = f"{uuid.uuid4().hex[:8]}_{_slug(name)}"
        dest_dir = CREATED_DIR / created_id
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / name
        written = 0
        with dest.open("wb") as fh:
            while chunk := await upload.read(1024 * 1024):
                written += len(chunk)
                if written > MAX_UPLOAD_BYTES:
                    fh.close()
                    shutil.rmtree(dest_dir, ignore_errors=True)
                    raise HTTPException(413, f"{name}: too large")
                fh.write(chunk)
        if written == 0:
            shutil.rmtree(dest_dir, ignore_errors=True)
            raise HTTPException(400, f"{name}: empty file")
        record = {
            "id": created_id,
            "filename": name,
            "source_name": name,
            "origin": origin,
            "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "size_bytes": written,
        }
        (dest_dir / "record.json").write_text(json.dumps(record, indent=2))
        created_list.append(record)
    return {"videos": created_list}


@app.post("/api/videos/{video_id}/publish")
def publish_to_created(video_id: str):
    """Copy a clip's rendered preview and compare into the Created vault."""
    video_dir = _video_dir_or_404(video_id)
    record = _read_record(video_dir)
    published = []
    for kind in ("preview", "compare"):
        src = video_dir / f"{kind}.mp4"
        if not src.exists():
            continue
        created_id = f"{uuid.uuid4().hex[:8]}_{record['slug']}_{kind}"
        dest_dir = CREATED_DIR / created_id
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest_dir / f"{record['slug']}_{kind}.mp4")
        entry = {
            "id": created_id,
            "filename": f"{record['slug']}_{kind}.mp4",
            "source_name": f"{record['slug']}_{kind}.mp4",
            "origin": f"studio:{kind}",
            "from_clip": record["filename"],
            "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "size_bytes": src.stat().st_size,
        }
        (dest_dir / "record.json").write_text(json.dumps(entry, indent=2))
        published.append(entry)
    if not published:
        raise HTTPException(404, "this clip has no rendered video to publish yet")
    return {"videos": published}


@app.delete("/api/created/{created_id}")
def delete_created(created_id: str):
    dest_dir = _created_dir_or_404(created_id)
    shutil.rmtree(dest_dir, ignore_errors=True)
    return {"deleted": created_id}


@app.get("/created-media/{created_id}/{rel_path:path}")
def created_media(created_id: str, rel_path: str):
    base = _created_dir_or_404(created_id)
    target = (base / rel_path).resolve()
    if not str(target).startswith(str(base.resolve())):
        raise HTTPException(400, "bad path")
    if not target.exists():
        raise HTTPException(404, f"missing {rel_path}")
    return FileResponse(target, media_type="video/mp4")


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "ffmpeg": ffmpeg_tool.ffmpeg_exe(),
        "data_dir": str(DATA_DIR),
        "scene_dir": str(SCENE_DIR),
    }


# --------------------------------------------------------------------------
# upload
# --------------------------------------------------------------------------

@app.post("/api/videos")
async def upload(files: list[UploadFile] = File(...)):
    if not files:
        raise HTTPException(400, "no files in the request")
    created = []
    for upload in files:
        name = Path(upload.filename or "clip.mp4").name
        suffix = Path(name).suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise HTTPException(
                415,
                f"{name}: unsupported type {suffix or '(none)'}. Allowed: {', '.join(sorted(ALLOWED_SUFFIXES))}",
            )
        video_id = f"{uuid.uuid4().hex[:8]}_{_slug(name)}"
        video_dir = UPLOAD_DIR / video_id
        video_dir.mkdir(parents=True, exist_ok=True)
        dest = video_dir / name
        written = 0
        with dest.open("wb") as fh:
            while chunk := await upload.read(1024 * 1024):
                written += len(chunk)
                if written > MAX_UPLOAD_BYTES:
                    fh.close()
                    shutil.rmtree(video_dir, ignore_errors=True)
                    raise HTTPException(413, f"{name}: larger than {MAX_UPLOAD_BYTES // (1024*1024)} MB")
                fh.write(chunk)
        if written == 0:
            shutil.rmtree(video_dir, ignore_errors=True)
            raise HTTPException(400, f"{name}: empty file")
        record = {
            "id": video_id,
            "slug": _slug(name),
            "filename": name,
            "source_name": name,
            "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "size_bytes": written,
            "status": "uploaded",
        }
        created.append(_write_record(video_dir, record))
    return {"videos": created}


@app.get("/api/videos")
def list_videos():
    return {"videos": _list_records()}


@app.get("/api/videos/{video_id}")
def get_video(video_id: str):
    video_dir = _video_dir_or_404(video_id)
    record = _read_record(video_dir)
    record["analysis"] = analyzer.load_analysis(video_dir)
    spec_path = video_dir / "spec.json"
    record["spec"] = json.loads(spec_path.read_text()) if spec_path.exists() else None
    record["scene_slug"] = record.get("scene_slug")
    return record


@app.delete("/api/videos/{video_id}")
def delete_video(video_id: str):
    video_dir = _video_dir_or_404(video_id)
    shutil.rmtree(video_dir, ignore_errors=True)
    return {"deleted": video_id}


# --------------------------------------------------------------------------
# analysis
# --------------------------------------------------------------------------

@app.post("/api/videos/{video_id}/analyze")
def analyze_video(video_id: str, target_frames: int = 110):
    video_dir = _video_dir_or_404(video_id)
    record = _read_record(video_dir)
    source = _source_path(video_dir, record)
    if not source.exists():
        raise HTTPException(404, "source file is gone")

    started = time.time()
    try:
        result, samples = analyzer.analyze(source, video_dir, target_frames=target_frames)
    except Exception as exc:  # decode failure etc.
        raise HTTPException(422, f"analysis failed: {exc}") from exc

    storyboard.contact_sheet(samples, video_dir / "contact_sheet.png")
    shots = [analyzer.Shot(**s) for s in result["shots"]]
    storyboard.shot_strip(shots, video_dir, video_dir / "shot_strip.png")
    storyboard.activity_graph(result["activity"], video_dir / "activity.png")

    analyzer.write_analysis(video_dir, result)
    record["status"] = "analyzed"
    record["analysis_seconds"] = round(time.time() - started, 2)
    _write_record(video_dir, record)

    spec_path = video_dir / "spec.json"
    if not spec_path.exists():
        spec_path.write_text(json.dumps(draft_mod.draft_spec(result, record["filename"]), indent=2))
    return {"analysis": result, "elapsed_seconds": record["analysis_seconds"]}


@app.get("/api/videos/{video_id}/analysis")
def get_analysis(video_id: str):
    video_dir = _video_dir_or_404(video_id)
    analysis = analyzer.load_analysis(video_dir)
    if analysis is None:
        raise HTTPException(404, "not analysed yet")
    return analysis


@app.get("/api/videos/{video_id}/brief")
def get_brief(video_id: str):
    video_dir = _video_dir_or_404(video_id)
    record = _read_record(video_dir)
    analysis = analyzer.load_analysis(video_dir)
    if analysis is None:
        raise HTTPException(404, "analyse the clip first")
    spec_path = video_dir / "spec.json"
    spec = json.loads(spec_path.read_text()) if spec_path.exists() else None
    text = brief_mod.build_brief(record, analysis, spec)
    (video_dir / "brief.md").write_text(text)
    return PlainTextResponse(text, media_type="text/markdown")


# --------------------------------------------------------------------------
# spec
# --------------------------------------------------------------------------

@app.get("/api/videos/{video_id}/spec")
def get_spec(video_id: str):
    video_dir = _video_dir_or_404(video_id)
    spec_path = video_dir / "spec.json"
    if not spec_path.exists():
        raise HTTPException(404, "no spec yet -- draft one first")
    return json.loads(spec_path.read_text())


@app.put("/api/videos/{video_id}/spec")
async def put_spec(video_id: str, request: Request):
    video_dir = _video_dir_or_404(video_id)
    body = await request.body()
    try:
        spec = json.loads(body.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(400, f"spec is not valid JSON: {exc}") from exc
    if not isinstance(spec, dict) or not isinstance(spec.get("cues"), list):
        raise HTTPException(400, "spec must be an object with a 'cues' list")
    (video_dir / "spec.json").write_text(json.dumps(spec, indent=2))
    # stale renders no longer describe the spec
    for stale in ("preview.mp4", "compare.mp4"):
        (video_dir / stale).unlink(missing_ok=True)
    record = _read_record(video_dir)
    _write_record(video_dir, record)
    return {"ok": True, "cues": len(spec["cues"]), "duration": preview_mod.spec_duration(spec)}


@app.post("/api/videos/{video_id}/spec/draft")
def draft_spec(video_id: str):
    video_dir = _video_dir_or_404(video_id)
    record = _read_record(video_dir)
    analysis = analyzer.load_analysis(video_dir)
    if analysis is None:
        raise HTTPException(404, "analyse the clip first")
    spec = draft_mod.draft_spec(analysis, record["filename"])
    (video_dir / "spec.json").write_text(json.dumps(spec, indent=2))
    for stale in ("preview.mp4", "compare.mp4"):
        (video_dir / stale).unlink(missing_ok=True)
    return spec


# --------------------------------------------------------------------------
# preview / scene / compare
# --------------------------------------------------------------------------

@app.post("/api/videos/{video_id}/preview")
def render_preview(video_id: str, fps: int = PREVIEW_FPS):
    video_dir = _video_dir_or_404(video_id)
    spec_path = video_dir / "spec.json"
    if not spec_path.exists():
        raise HTTPException(404, "no spec to render")
    spec = json.loads(spec_path.read_text())
    out = video_dir / "preview.mp4"
    started = time.time()
    try:
        stats = preview_mod.render_spec(spec, video_dir, out, size=PREVIEW_SIZE, fps=fps)
    except Exception as exc:
        raise HTTPException(422, f"preview render failed: {exc}") from exc
    stats["elapsed_seconds"] = round(time.time() - started, 2)
    record = _read_record(video_dir)
    record["preview"] = stats
    record["status"] = "previewed"
    _write_record(video_dir, record)
    return stats


@app.get("/api/videos/{video_id}/preview.mp4")
def get_preview(video_id: str):
    video_dir = _video_dir_or_404(video_id)
    path = video_dir / "preview.mp4"
    if not path.exists():
        raise HTTPException(404, "no preview rendered yet")
    return FileResponse(path, media_type="video/mp4")


@app.post("/api/videos/{video_id}/scene")
def generate_scene(video_id: str):
    video_dir = _video_dir_or_404(video_id)
    record = _read_record(video_dir)
    spec_path = video_dir / "spec.json"
    if not spec_path.exists():
        raise HTTPException(404, "no spec to generate from")
    spec = json.loads(spec_path.read_text())
    slug = f"{record['slug']}_{video_id.split('_')[0]}"
    dest = SCENE_DIR / f"{slug}.py"
    spec_to_manim.write_scene(
        spec, slug, dest, source_name=record["filename"], class_slug=record["slug"]
    )
    record["scene_slug"] = slug
    record["scene_path"] = str(dest)
    record["status"] = "scene-generated"
    _write_record(video_dir, record)
    return {"slug": slug, "path": str(dest), "source": dest.read_text()}


@app.get("/api/videos/{video_id}/scene.py")
def get_scene_source(video_id: str):
    video_dir = _video_dir_or_404(video_id)
    record = _read_record(video_dir)
    if not record.get("scene_slug"):
        raise HTTPException(404, "no scene generated yet")
    path = SCENE_DIR / f"{record['scene_slug']}.py"
    if not path.exists():
        raise HTTPException(404, "scene file is gone")
    return PlainTextResponse(path.read_text(), media_type="text/x-python")


@app.get("/api/scenes")
def list_scenes():
    scenes = []
    for path in sorted(SCENE_DIR.glob("*.py")):
        scenes.append(
            {
                "slug": path.stem,
                "path": str(path),
                "bytes": path.stat().st_size,
                "modified": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(
                    timespec="seconds"
                ),
            }
        )
    return {"scenes": scenes}


@app.post("/api/videos/{video_id}/compare")
def render_compare(video_id: str):
    """Side-by-side: the reference clip next to the approximation preview."""
    video_dir = _video_dir_or_404(video_id)
    record = _read_record(video_dir)
    source = _source_path(video_dir, record)
    preview = video_dir / "preview.mp4"
    if not preview.exists():
        raise HTTPException(404, "render a preview first")
    out = video_dir / "compare.mp4"
    w, h = PREVIEW_SIZE
    base = (
        f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1[a];"
        f"[1:v]scale={w}:{h},setsar=1[b];"
        f"[a][b]hstack=inputs=2[v]"
    )
    args = [
        "-i", str(source),
        "-i", str(preview),
        "-filter_complex", base,
        "-map", "[v]",
        "-shortest",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "24",
        "-pix_fmt", "yuv420p",
        str(out),
    ]
    result = ffmpeg_tool.run(args)
    if result.returncode != 0:
        raise HTTPException(422, f"compare render failed:\n{result.stderr[-1500:]}")
    record["compare_bytes"] = out.stat().st_size
    _write_record(video_dir, record)
    return {"path": str(out), "bytes": out.stat().st_size}


@app.get("/api/videos/{video_id}/compare.mp4")
def get_compare(video_id: str):
    video_dir = _video_dir_or_404(video_id)
    path = video_dir / "compare.mp4"
    if not path.exists():
        raise HTTPException(404, "no comparison rendered yet")
    return FileResponse(path, media_type="video/mp4")


# --------------------------------------------------------------------------
# media (frames, contact sheets)
# --------------------------------------------------------------------------

@app.get("/media/{video_id}/{rel_path:path}")
def media(video_id: str, rel_path: str):
    video_dir = _video_dir_or_404(video_id)
    target = (video_dir / rel_path).resolve()
    if not str(target).startswith(str(video_dir.resolve())):
        raise HTTPException(400, "bad path")
    if not target.exists():
        raise HTTPException(404, f"missing {rel_path}")
    return FileResponse(target)


@app.get("/api/videos/{video_id}/frames")
def list_frames(video_id: str):
    video_dir = _video_dir_or_404(video_id)
    frames_dir = video_dir / "frames"
    if not frames_dir.exists():
        return {"frames": []}
    frames = sorted(frames_dir.glob("*.jpg"))
    fps = 30.0
    analysis = analyzer.load_analysis(video_dir)
    if analysis:
        fps = analysis["meta"]["fps"] or 30.0
    return {
        "frames": [
            {
                "path": f"frames/{p.name}",
                "index": int(p.stem),
                "t": round(int(p.stem) / fps, 3),
            }
            for p in frames
        ]
    }


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    """Surface real errors to the UI instead of a blank 500 page."""
    return JSONResponse(status_code=500, content={"detail": f"{type(exc).__name__}: {exc}"})
