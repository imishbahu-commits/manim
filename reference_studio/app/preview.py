"""Approximation preview: render a recreation spec to an mp4 with Pillow+ffmpeg.

This is NOT manim output.  ManimGL needs an OpenGL context, which does not
exist here (`glfw.init()` returns 0 with no DISPLAY).  What this renderer does
give you is honest timing, layout and pacing for the same spec that
`spec_to_manim` turns into a real manimgl scene -- so you can check that the
recreation beats match the reference before spending a render on it.

The spec is the single source of truth.  Geometry is in manim units:
x in [-7.111, 7.111], y in [-4, 4], exactly like the scene coordinate system.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import ffmpeg_tool
from .spec import duration as _spec_duration, normalize as _normalize
from .config import FRAME_HEIGHT, FRAME_WIDTH, MANIM_BACKGROUND, PREVIEW_FPS, PREVIEW_SIZE

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
]
BOLD_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
# manimgl's Text defaults to font_size 48 at 1920x1080; scale that with the
# preview's own resolution so relative sizing matches a real render.
FONT_PX_AT_1080 = 48


def _font_path(bold: bool) -> str:
    for p in (BOLD_FONT_CANDIDATES if bold else FONT_CANDIDATES):
        if Path(p).exists():
            return p
    return ""


def _font(scale: float, width_px: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    px = max(6, int(round(FONT_PX_AT_1080 * scale * width_px / 1920)))
    path = _font_path(bold)
    if path:
        return ImageFont.truetype(path, px)
    return ImageFont.load_default()


# --------------------------------------------------------------------------
# easing
# --------------------------------------------------------------------------

def _smoothstep(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def _ease(x: float, kind: str) -> float:
    x = min(max(x, 0.0), 1.0)
    if kind == "linear":
        return x
    if kind == "ease-out":
        return 1 - (1 - x) ** 3
    if kind == "ease-in":
        return x ** 3
    return _smoothstep(x)


def _dedent(text: str) -> str:
    """Strip the common leading whitespace, the way manim's Text does."""
    lines = [ln for ln in text.split("\n")]
    stripped = [ln.lstrip() for ln in lines]
    indents = [len(ln) - len(s) for ln, s in zip(lines, stripped) if s.strip()]
    cut = min(indents) if indents else 0
    return "\n".join(ln[cut:] if len(ln) >= cut else ln for ln in lines)


# --------------------------------------------------------------------------
# geometry helpers
# --------------------------------------------------------------------------

def to_px(point, size) -> tuple[float, float]:
    w, h = size
    x = (point[0] / FRAME_WIDTH + 0.5) * w
    y = (0.5 - point[1] / FRAME_HEIGHT) * h
    return x, y


def px_per_unit(size) -> float:
    return size[0] / FRAME_WIDTH


def spec_duration(spec: dict) -> float:
    """How long a spec runs. Kept here for callers; implemented in app/spec.py."""
    return _spec_duration(spec)


# --------------------------------------------------------------------------
# per-cue animation state
# --------------------------------------------------------------------------

def _cue_state(cue: dict, t: float, total: float) -> dict | None:
    """Where a cue is at time t: alpha, scale, offset, rotation, draw progress."""
    enter = cue.get("enter") or {}
    exit_ = cue.get("exit") or {"t": total, "dur": 0.0}
    t_in = float(enter.get("t", 0.0))
    dur_in = max(float(enter.get("dur", 0.5)), 1e-4)
    t_out = float(exit_.get("t", total))
    dur_out = float(exit_.get("dur", 0.5))
    anim_in = enter.get("anim", "fade")
    anim_out = exit_.get("anim", "fade")
    easing = enter.get("easing", "smooth")

    if t < t_in:
        return None
    if t > t_out + dur_out:
        return None

    alpha = 1.0
    scale = 1.0
    offset = [0.0, 0.0]
    progress = 1.0
    rotation = float(cue.get("rotation", 0.0))

    # --- entrance -------------------------------------------------------
    if anim_in == "appear":
        pass
    elif t < t_in + dur_in:
        p = _ease((t - t_in) / dur_in, easing)
        if anim_in == "fade":
            alpha = p
        elif anim_in == "write":
            alpha = min(1.0, p * 2.2)
            progress = p
        elif anim_in in ("draw", "show-creation"):
            progress = p
        elif anim_in == "zoom":
            scale = 0.2 + 0.8 * p
            alpha = p
        elif anim_in.startswith("slide"):
            direction = anim_in.split("-")[-1]
            dist = 2.2
            start = {"left": (-dist, 0), "right": (dist, 0), "up": (0, dist), "down": (0, -dist)}.get(
                direction, (0, dist)
            )
            offset = [start[0] * (1 - p), start[1] * (1 - p)]
            alpha = p
        elif anim_in == "count":
            alpha = 1.0
            progress = p
        else:
            alpha = p

    # --- exit ------------------------------------------------------------
    if t >= t_out and dur_out > 0:
        p = _ease((t - t_out) / dur_out, exit_.get("easing", "smooth"))
        if anim_out == "fade":
            alpha *= 1 - p
        elif anim_out == "zoom":
            scale *= 1 + 0.8 * p
            alpha *= 1 - p
        elif anim_out.startswith("slide"):
            direction = anim_out.split("-")[-1]
            dist = 2.2
            delta = {"left": (-dist, 0), "right": (dist, 0), "up": (0, dist), "down": (0, -dist)}.get(
                direction, (0, dist)
            )
            offset = [offset[0] + delta[0] * p, offset[1] + delta[1] * p]
            alpha *= 1 - p
        else:
            alpha *= 1 - p

    # --- moves -----------------------------------------------------------
    pos = list(cue.get("at") or [0.0, 0.0])
    for m in cue.get("moves", []) or []:
        mt, mdur = float(m["t"]), max(float(m.get("dur", 1.0)), 1e-4)
        if t <= mt:
            break
        p = _ease(min(1.0, (t - mt) / mdur), m.get("easing", "smooth"))
        if "to" in m:
            pos = [pos[0] + (m["to"][0] - pos[0]) * p, pos[1] + (m["to"][1] - pos[1]) * p]
        if "scale" in m:
            scale *= 1 + (float(m["scale"]) - 1) * p
        if "rotation" in m:
            rotation += (float(m["rotation"]) - rotation) * p

    if alpha <= 0.004:
        return None
    return {
        "alpha": alpha,
        "scale": scale,
        "offset": offset,
        "progress": progress,
        "rotation": rotation,
        "pos": pos,
    }


def _camera_state(spec: dict, t: float) -> dict:
    camera = spec.get("camera") or {}
    shift = [0.0, 0.0]
    scale = 1.0
    for m in camera.get("moves", []) or []:
        mt, mdur = float(m["t"]), max(float(m.get("dur", 1.0)), 1e-4)
        if t <= mt:
            break
        p = _ease(min(1.0, (t - mt) / mdur), m.get("easing", "smooth"))
        if "shift" in m:
            shift = [shift[0] + (m["shift"][0] - shift[0]) * p, shift[1] + (m["shift"][1] - shift[1]) * p]
        if "scale" in m:
            scale *= 1 + (float(m["scale"]) - 1) * p
    return {"shift": shift, "scale": scale}


# --------------------------------------------------------------------------
# drawing individual cue types
# --------------------------------------------------------------------------

def _stroke(cue: dict) -> int:
    return max(1, int(cue.get("stroke_width", 3)))


def _draw_text(layer: Image.Image, cue: dict, state: dict, size) -> None:
    d = ImageDraw.Draw(layer)
    text = _dedent(cue.get("text", ""))
    scale = float(cue.get("scale", 1.0)) * state["scale"]
    font = _font(scale, size[0], bool(cue.get("bold")))
    color = tuple(int(cue.get("color", "#ffffff").lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    lines = text.split("\n")
    line_gap = 1.25
    boxes = [d.textbbox((0, 0), ln, font=font) for ln in lines]
    heights = [(b[3] - b[1]) for b in boxes]
    widths = [(b[2] - b[0]) for b in boxes]
    lh = (max(heights) if heights else 0) * line_gap
    total_h = lh * len(lines)
    cx, cy = to_px(state["pos"], size)
    align = cue.get("align", "center")
    y = cy - total_h / 2
    # "write" reveals left to right across the whole block.
    reveal_w = state["progress"] * (max(widths) if widths else 0) * 1.05
    for i, ln in enumerate(lines):
        w = widths[i]
        if align == "left":
            x = cx
        elif align == "right":
            x = cx - w
        else:
            x = cx - w / 2
        if reveal_w < w:
            # clip this line to the reveal width by masking on a temp layer
            sub = Image.new("RGBA", layer.size, (0, 0, 0, 0))
            sd = ImageDraw.Draw(sub)
            sd.text((x, y - boxes[i][1]), ln, font=font, fill=color + (255,))
            mask = Image.new("L", layer.size, 0)
            ImageDraw.Draw(mask).rectangle([0, 0, x - 0 + reveal_w, layer.size[1]], fill=255)
            layer.paste(sub, (0, 0), mask)
        else:
            d.text((x, y - boxes[i][1]), ln, font=font, fill=color + (255,))
        y += lh


def _draw_rect(layer, cue, state, size) -> None:
    d = ImageDraw.Draw(layer)
    ppu = px_per_unit(size)
    w = float(cue.get("width", 2.0)) * ppu * state["scale"]
    h = float(cue.get("height", 1.0)) * ppu * state["scale"]
    cx, cy = to_px(state["pos"], size)
    box = [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
    color = cue.get("color", "#ffffff")
    fill = cue.get("fill_color")
    if state["progress"] < 1.0:
        # reveal as a growing box outline (approximation of ShowCreation)
        w *= state["progress"]
        h = max(h * state["progress"], 1)
        box = [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
    if fill:
        d.rectangle(box, fill=fill, outline=color, width=_stroke(cue))
    else:
        d.rectangle(box, outline=color, width=_stroke(cue))


def _draw_ellipse(layer, cue, state, size) -> None:
    d = ImageDraw.Draw(layer)
    ppu = px_per_unit(size)
    # A "circle" cue may give a radius instead of a width/height; honour both
    # so the preview matches what spec_to_manim emits.
    width = cue.get("width")
    height = cue.get("height")
    if cue.get("radius") is not None:
        width = height = 2 * float(cue["radius"])
    w = float(width if width is not None else 2.0) * ppu * state["scale"]
    h = float(height if height is not None else 2.0) * ppu * state["scale"]
    cx, cy = to_px(state["pos"], size)
    box = [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
    fill = cue.get("fill_color")
    if fill:
        d.ellipse(box, fill=fill, outline=cue.get("color", "#ffffff"), width=_stroke(cue))
    else:
        d.ellipse(box, outline=cue.get("color", "#ffffff"), width=_stroke(cue))


def _draw_dot(layer, cue, state, size) -> None:
    d = ImageDraw.Draw(layer)
    ppu = px_per_unit(size)
    r = float(cue.get("radius", 0.08)) * ppu * state["scale"]
    cx, cy = to_px(state["pos"], size)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=cue.get("color", "#ffffff"))


def _draw_line(layer, cue, state, size, arrow: bool = False) -> None:
    d = ImageDraw.Draw(layer)
    start = to_px(cue.get("start", [-2, 0]), size)
    end = to_px(cue.get("end", [2, 0]), size)
    cx, cy = to_px(state["pos"], size)
    origin = to_px([0, 0], size)
    ox, oy = cx - origin[0], cy - origin[1]
    start = (start[0] + ox, start[1] + oy)
    end = (end[0] + ox, end[1] + oy)
    if state["progress"] < 1.0:
        end = (start[0] + (end[0] - start[0]) * state["progress"], start[1] + (end[1] - start[1]) * state["progress"])
    color = cue.get("color", "#ffffff")
    d.line([start, end], fill=color, width=_stroke(cue))
    if arrow:
        ang = math.atan2(end[1] - start[1], end[0] - start[0])
        head = 14 * state["scale"]
        for da in (2.5, -2.5):
            d.line(
                [end, (end[0] - head * math.cos(ang + da * 0.15), end[1] - head * math.sin(ang + da * 0.15))],
                fill=color,
                width=_stroke(cue),
            )


def _draw_curve(layer, cue, state, size) -> None:
    d = ImageDraw.Draw(layer)
    x_range = cue.get("x_range") or [-5, 5, 0.05]
    xs = np.arange(x_range[0], x_range[1] + 1e-9, x_range[2] if len(x_range) > 2 else 0.05)
    points = cue.get("points")
    if points:
        pts = [(float(p[0]), float(p[1])) for p in points]
    else:
        formula = cue.get("formula", "x")
        namespace = {
            "x": xs,
            "np": np,
            "sin": np.sin,
            "cos": np.cos,
            "tan": np.tan,
            "exp": np.exp,
            "log": np.log,
            "sqrt": np.sqrt,
            "abs": np.abs,
            "pi": np.pi,
        }
        ys = eval(formula, {"__builtins__": {}}, namespace)  # spec is locally authored
        pts = list(zip(xs.tolist(), np.asarray(ys).tolist()))
    if len(pts) < 2:
        return
    n = max(2, int(len(pts) * state["progress"]))
    cx, cy = to_px(state["pos"], size)
    origin = to_px([0, 0], size)
    ox, oy = cx - origin[0], cy - origin[1]
    px = [(to_px(p, size)[0] + ox, to_px(p, size)[1] + oy) for p in pts[:n]]
    d.line(px, fill=cue.get("color", "#ffffff"), width=_stroke(cue))


def _draw_axes(layer, cue, state, size) -> None:
    d = ImageDraw.Draw(layer)
    x_range = cue.get("x_range") or [-7, 7, 1]
    y_range = cue.get("y_range") or [-4, 4, 1]
    color = cue.get("color", "#555555")
    axis_color = cue.get("axis_color", "#bbbbbb")
    cx, cy = to_px(state["pos"], size)
    origin = to_px([0, 0], size)
    ox, oy = cx - origin[0], cy - origin[1]
    show_labels = cue.get("labels", True)
    font = _font(0.45 * float(cue.get("label_scale", 1.0)), size[0])

    def p(point):
        x, y = to_px(point, size)
        return (x + ox, y + oy)

    x0, x1, xstep = x_range[0], x_range[1], x_range[2]
    y0, y1, ystep = y_range[0], y_range[1], y_range[2]
    v = x0
    while v <= x1 + 1e-9:
        col = axis_color if abs(v) < 1e-9 else color
        d.line([p((v, y0)), p((v, y1))], fill=col, width=1 if abs(v) > 1e-9 else 2)
        if show_labels and abs(v) > 1e-9:
            lx, ly = p((v, 0))
            d.text((lx - 4, ly + 4), f"{v:g}", font=font, fill=axis_color)
        v += xstep
    v = y0
    while v <= y1 + 1e-9:
        col = axis_color if abs(v) < 1e-9 else color
        d.line([p((x0, v)), p((x1, v))], fill=col, width=1 if abs(v) > 1e-9 else 2)
        if show_labels and abs(v) > 1e-9:
            lx, ly = p((0, v))
            d.text((lx + 5, ly - 8), f"{v:g}", font=font, fill=axis_color)
        v += ystep


def _draw_number(layer, cue, state, size) -> None:
    d = ImageDraw.Draw(layer)
    value = float(cue.get("value", 0))
    decimals = int(cue.get("decimals", 0))
    if cue.get("enter", {}).get("anim") == "count":
        # count up from `start` (default 0), matching ChangeDecimalToValue
        start = float(cue.get("start", 0))
        value = start + (value - start) * state["progress"]
    text = f"{value:.{decimals}f}"
    font = _font(float(cue.get("scale", 1.0)) * state["scale"], size[0], bool(cue.get("bold")))
    color = tuple(int(cue.get("color", "#ffffff").lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    cx, cy = to_px(state["pos"], size)
    box = d.textbbox((0, 0), text, font=font)
    d.text((cx - (box[2] - box[0]) / 2, cy - (box[3] - box[1]) / 2 - box[1]), text, font=font, fill=color + (255,))


def _draw_image(layer, cue, state, size, video_dir: Path) -> None:
    src = video_dir / cue["src"] if not Path(cue["src"]).is_absolute() else Path(cue["src"])
    if not src.exists():
        return
    from PIL import Image as PILImage

    img = PILImage.open(src).convert("RGBA")
    ppu = px_per_unit(size)
    w = float(cue.get("width", 4.0)) * ppu * state["scale"]
    h = w * img.size[1] / img.size[0]
    img = img.resize((max(1, int(w)), max(1, int(h))), PILImage.LANCZOS)
    if state["alpha"] < 1.0:
        a = img.getchannel("A").point(lambda v: int(v * state["alpha"]))
        img.putalpha(a)
    cx, cy = to_px(state["pos"], size)
    layer.alpha_composite(img, (int(cx - w / 2), int(cy - h / 2)))


DRAWERS = {
    "rect": _draw_rect,
    "rectangle": _draw_rect,
    "circle": _draw_ellipse,
    "ellipse": _draw_ellipse,
    "dot": _draw_dot,
    "line": lambda l, c, s, sz: _draw_line(l, c, s, sz, arrow=False),
    "arrow": lambda l, c, s, sz: _draw_line(l, c, s, sz, arrow=True),
    "curve": _draw_curve,
    "graph": _draw_curve,
    "axes": _draw_axes,
    "number-plane": _draw_axes,
    "number": _draw_number,
    "text": _draw_text,
    "image": None,  # handled separately: needs the video directory
}


# --------------------------------------------------------------------------
# rendering
# --------------------------------------------------------------------------

def _apply_camera(layer: Image.Image, camera: dict, size) -> Image.Image:
    scale = camera["scale"]
    if abs(scale - 1) < 1e-4 and all(abs(v) < 1e-4 for v in camera["shift"]):
        return layer
    ppu = px_per_unit(size)
    shift_px = (camera["shift"][0] * ppu, -camera["shift"][1] * ppu)
    cx, cy = size[0] / 2, size[1] / 2
    inv = 1.0 / scale
    coeffs = (
        inv,
        0,
        -cx * inv + cx - shift_px[0],
        0,
        inv,
        -cy * inv + cy - shift_px[1],
    )
    return layer.transform(size, Image.AFFINE, coeffs, resample=Image.BICUBIC)


def render_frame(spec: dict, t: float, size, video_dir: Path) -> Image.Image:
    """Composite every visible cue at time t onto the background."""
    if not spec.get("_normalized"):
        spec = _normalize(spec)
    bg = spec.get("background", MANIM_BACKGROUND)
    base = Image.new("RGBA", size, bg)
    camera = _camera_state(spec, t)
    total = spec_duration(spec)
    scene = Image.new("RGBA", size, (0, 0, 0, 0))

    for cue in spec.get("cues", []):
        state = _cue_state(cue, t, total)
        if state is None:
            continue
        ctype = cue.get("type", "rect")
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        if ctype == "image":
            _draw_image(layer, cue, state, size, video_dir)
        else:
            drawer = DRAWERS.get(ctype)
            if drawer is None:
                continue
            drawer(layer, cue, state, size)
        if abs(state["rotation"]) > 1e-3:
            anchor = to_px(state["pos"], size)
            layer = layer.rotate(state["rotation"], center=anchor, resample=Image.BICUBIC)
        if state["alpha"] < 0.999 and ctype != "image":
            a = layer.getchannel("A").point(lambda v, al=state["alpha"]: int(v * al))
            layer.putalpha(a)
        scene = Image.alpha_composite(scene, layer)

    scene = _apply_camera(scene, camera, size)
    base.alpha_composite(scene)
    return base.convert("RGB")


def render_spec(
    spec: dict,
    video_dir: Path,
    out_mp4: Path,
    size: tuple[int, int] = PREVIEW_SIZE,
    fps: int | None = None,
) -> dict:
    """Render the whole spec to an mp4 and return stats about the render."""
    fps = int(fps or spec.get("fps") or PREVIEW_FPS)
    spec = _normalize(spec)
    spec["_normalized"] = True
    duration = spec_duration(spec)
    n_frames = max(1, int(round(duration * fps)))
    count = {"n": 0}

    def frames():
        for i in range(n_frames):
            t = i / fps
            img = render_frame(spec, t, size, video_dir)
            count["n"] += 1
            yield np.asarray(img, dtype=np.uint8)

    ffmpeg_tool.encode_frames(frames(), size, fps, out_mp4)
    return {
        "path": str(out_mp4),
        "frames": count["n"],
        "fps": fps,
        "duration": round(duration, 3),
        "size": list(size),
        "bytes": out_mp4.stat().st_size,
        "cues": len(spec.get("cues", [])),
    }
