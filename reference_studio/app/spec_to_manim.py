"""Turn a recreation spec into a real manimgl scene file.

The spec is the same one `preview.py` renders, so what you watch in the browser
is what the generated scene describes.  The generated file is a *scaffold*: it
is valid, runnable manimlib code, but it is linearised (one `self.play` at a
time) and mechanical.  The point of the studio is that you then hand-edit it
into the scene you actually want -- re-parallelise with multiple animations in
one `self.play`, swap `Text` for `Tex`, add easing and staging.
"""

from __future__ import annotations

import re
from pathlib import Path

from .spec import issues as spec_issues, normalize as normalize_spec

SHIFT_CONST = {"left": "RIGHT", "right": "LEFT", "up": "DOWN", "down": "UP"}


def _p(point, default=(0.0, 0.0)) -> tuple[float, float]:
    p = point or default
    return (float(p[0]), float(p[1]))


def _vect3(point) -> str:
    x, y = _p(point)
    return f"[{x:g}, {y:g}, 0]"


def _py(value) -> str:
    """Format a float the way it should read in source."""
    f = float(value)
    return f"{f:g}"


def _color(value: str | None) -> str | None:
    if not value:
        return None
    return f'"{value}"' if str(value).startswith("#") else str(value)


def _valid_ident(text: str, fallback: str) -> str:
    ident = re.sub(r"[^0-9a-zA-Z_]+", "_", str(text).strip())
    ident = re.sub(r"_+", "_", ident).strip("_")
    if not ident or ident[0].isdigit():
        ident = f"{fallback}_{ident}" if ident else fallback
    return ident.lower()


def _class_name(slug: str) -> str:
    parts = [p for p in re.split(r"[^0-9a-zA-Z]+", slug) if p]
    name = "".join(p.capitalize() for p in parts) or "Scene"
    if name[0].isdigit():
        name = "R" + name
    return name + "Scene"


def _mobject_lines(cue: dict, var: str, indent: str) -> list[str]:
    ctype = cue.get("type", "rect")
    color = _color(cue.get("color", "#ffffff"))
    lines: list[str] = []

    if ctype in ("text", "number", "image", "curve", "graph", "axes", "number-plane"):
        if ctype == "text":
            font_size = int(round(48 * float(cue.get("scale", 1.0))))
            text = str(cue.get("text", ""))
            lines.append(f"{var} = Text({text!r}, font_size={font_size})")
        elif ctype == "number":
            dec = int(cue.get("decimals", 0))
            # a "count" entrance animates from `start` up to `value`, so the
            # mobject has to be built at the start of that range
            counts_up = (cue.get("enter") or {}).get("anim") == "count"
            value = float(cue.get("start", 0)) if counts_up else float(cue.get("value", 0))
            lines.append(f"{var} = DecimalNumber({_py(value)}, num_decimal_places={dec})")
        elif ctype == "image":
            lines.append(f'{var} = ImageMobject(r"{cue.get("src", "")}", height={_py(cue.get("height", 3.0))})')
        elif ctype in ("curve", "graph"):
            if cue.get("points"):
                pts = ", ".join(_vect3(p) for p in cue["points"])
                lines.append(f"{var} = VMobject()")
                lines.append(f"{var}.set_points_as_corners([{pts}])")
            else:
                formula = cue.get("formula", "x")
                x0, x1, xstep = (cue.get("x_range") or [-7, 7, 0.05])[:3]
                lines.append(
                    f"{var} = FunctionGraph(lambda x: {formula}, x_range=({_py(x0)}, {_py(x1)}, {_py(xstep)}))"
                )
        elif ctype == "axes":
            x = cue.get("x_range") or [-7, 7, 1]
            y = cue.get("y_range") or [-4, 4, 1]
            lines.append(
                f"{var} = Axes(x_range=({_py(x[0])}, {_py(x[1])}, {_py(x[2])}), "
                f"y_range=({_py(y[0])}, {_py(y[1])}, {_py(y[2])}), "
                f'axis_config={{"include_tip": False}})'
            )
        else:  # number-plane
            x = cue.get("x_range") or [-8, 8, 1]
            y = cue.get("y_range") or [-4, 4, 1]
            lines.append(
                f"{var} = NumberPlane(x_range=({_py(x[0])}, {_py(x[1])}, {_py(x[2])}), "
                f"y_range=({_py(y[0])}, {_py(y[1])}, {_py(y[2])}))"
            )
    else:
        if ctype in ("rect", "rectangle"):
            lines.append(
                f"{var} = Rectangle(width={_py(cue.get('width', 2))}, height={_py(cue.get('height', 1))})"
            )
        elif ctype == "circle":
            radius = cue.get("radius")
            if radius is None:
                radius = float(cue.get("width", 2)) / 2
            lines.append(f"{var} = Circle(radius={_py(radius)})")
        elif ctype == "ellipse":
            lines.append(
                f"{var} = Ellipse(width={_py(cue.get('width', 2))}, height={_py(cue.get('height', 2))})"
            )
        elif ctype == "dot":
            lines.append(f"{var} = Dot(radius={_py(cue.get('radius', 0.08))})")
        elif ctype in ("line", "arrow"):
            start, end = _vect3(cue.get("start", [-2, 0])), _vect3(cue.get("end", [2, 0]))
            cls = "Arrow" if ctype == "arrow" else "Line"
            extra = ", buff=0" if ctype == "arrow" else ""
            lines.append(f"{var} = {cls}({start}, {end}{extra})")

    if color and ctype != "dot":
        lines.append(f"{var}.set_color({color})")
    if cue.get("fill_color"):
        opacity = _py(cue.get("fill_opacity", 1.0))
        lines.append(f"{var}.set_fill({_color(cue['fill_color'])}, opacity={opacity})")
    if cue.get("stroke_width") is not None:
        lines.append(f"{var}.set_stroke(width={_py(cue['stroke_width'])})")
    if cue.get("at"):
        lines.append(f"{var}.move_to({_vect3(cue['at'])})")
    if cue.get("rotation"):
        lines.append(f"{var}.rotate({_py(cue['rotation'])} * DEGREES)")
    return [indent + ln for ln in lines]


def _enter_anim(cue: dict, var: str) -> str:
    enter = cue.get("enter") or {}
    anim = enter.get("anim", "fade")
    if anim == "write":
        return f"Write({var})"
    if anim in ("draw", "show-creation"):
        return f"ShowCreation({var})"
    if anim == "zoom":
        return f"GrowFromCenter({var})"
    if anim == "count":
        return f"ChangeDecimalToValue({var}, {float(cue.get('value', 0)):g})"
    if anim.startswith("slide"):
        direction = SHIFT_CONST.get(anim.split("-")[-1], "RIGHT")
        return f"FadeIn({var}, shift={direction} * 2.2)"
    return f"FadeIn({var})"


def _exit_anim(cue: dict, var: str) -> str:
    exit_ = cue.get("exit") or {}
    anim = exit_.get("anim", "fade")
    if anim == "zoom":
        return f"FadeOut({var}, scale=1.8)"
    if anim.startswith("slide"):
        direction = SHIFT_CONST.get(anim.split("-")[-1], "RIGHT")
        return f"FadeOut({var}, shift={direction} * 2.2)"
    return f"FadeOut({var})"


def _events(spec: dict) -> list[tuple[float, int, str, dict, dict]]:
    """Flatten the spec into a time-ordered event list.

    Each event: (time, order, kind, cue, payload).  `order` breaks ties so an
    entrance always precedes moves, and moves precede an exit at the same time.
    """
    events = []
    for cue in spec.get("cues", []):
        enter = cue.get("enter") or {}
        exit_ = cue.get("exit") or {}
        events.append((float(enter.get("t", 0.0)), 0, "enter", cue, {}))
        for m in cue.get("moves", []) or []:
            events.append((float(m["t"]), 1, "move", cue, m))
        if exit_:
            events.append((float(exit_["t"]), 2, "exit", cue, {}))
    events.sort(key=lambda e: (e[0], e[1]))
    return events


def generate_scene(
    spec: dict, slug: str, source_name: str = "", class_slug: str | None = None
) -> str:
    """Return manimgl source for the spec.

    `slug` names the file (it carries the clip id, so files do not collide);
    `class_slug` names the class, and should stay human-readable.
    """
    notes = spec_issues(spec)
    spec = normalize_spec(spec)
    class_name = _class_name(spec.get("class_name") or class_slug or slug)
    background = spec.get("background", "#333333")
    out: list[str] = []
    out.append("from manimlib import *")
    out.append("")
    out.append("")
    out.append(f"class {class_name}(Scene):")
    out.append('    """')
    out.append(f"    Generated by Reference Studio from {source_name or 'a recreation spec'}.")
    out.append("")
    out.append("    This is a scaffold, not the finished scene.  It plays one animation")
    out.append("    at a time in spec order.  Edit freely: fold simultaneous beats into a")
    out.append("    single self.play(...), swap Text for Tex, retime, restage.")
    out.append("")
    out.append(f"        manimgl {slug}.py {class_name} -w")
    out.append('    """')
    out.append("")
    out.append("    def construct(self):")
    out.append(f'        self.camera.background_color = "{background}"')
    out.append("")

    vars_by_id: dict[str, str] = {}
    last_time = 0.0
    emitted_any = False

    for time, _order, kind, cue, payload in _events(spec):
        cue_id = cue.get("id") or f"{cue.get('type', 'cue')}_{id(cue) % 9999}"
        var = vars_by_id.get(cue_id)
        indent = "        "

        if kind == "enter":
            if var is None:
                var = _valid_ident(cue_id, "mobject")
                # keep variable names unique across cues
                base, n = var, 2
                while var in vars_by_id.values():
                    var = f"{base}_{n}"
                    n += 1
                vars_by_id[cue_id] = var
                if cue.get("label"):
                    out.append(f"{indent}# {cue['label']}")
                for note in cue.get("_clamped", []) or []:
                    out.append(f"{indent}# adjusted: {note}")
                out.extend(_mobject_lines(cue, var, indent))
            gap = time - last_time
            if gap > 0.02:
                out.append(f"{indent}self.wait({_py(gap)})")
            enter = cue.get("enter") or {}
            run_time = float(enter.get("dur", 0.5))
            anim = enter.get("anim", "fade")
            if anim == "appear":
                out.append(f"{indent}self.add({var})")
            else:
                out.append(f"{indent}self.play({_enter_anim(cue, var)}, run_time={_py(run_time)})")
            last_time = time + run_time
            emitted_any = True
        elif kind == "move":
            if var is None:
                continue
            dur = float(payload.get("dur", 1.0))
            gap = time - last_time
            if gap > 0.02:
                out.append(f"{indent}self.wait({_py(gap)})")
            if "to" in payload:
                out.append(
                    f"{indent}self.play({var}.animate.move_to({_vect3(payload['to'])}), run_time={_py(dur)})"
                )
            if "scale" in payload:
                out.append(f"{indent}self.play({var}.animate.scale({_py(payload['scale'])}), run_time={_py(dur)})")
            if "rotation" in payload:
                out.append(
                    f"{indent}self.play({var}.animate.rotate({_py(payload['rotation'])} * DEGREES), run_time={_py(dur)})"
                )
            last_time = time + dur
        elif kind == "exit":
            if var is None:
                continue
            exit_ = cue.get("exit") or {}
            dur = float(exit_.get("dur", 0.5))
            gap = time - last_time
            if gap > 0.02:
                out.append(f"{indent}self.wait({_py(gap)})")
            if dur <= 0.02:
                # a zero-length exit is a cut, not an animation
                out.append(f"{indent}self.remove({var})")
                last_time = time
            else:
                out.append(f"{indent}self.play({_exit_anim(cue, var)}, run_time={_py(dur)})")
                last_time = time + dur

    camera = spec.get("camera") or {}
    if camera.get("moves"):
        out.append("")
        out.append("        # The spec also moves the camera. That cannot be generated safely")
        out.append("        # (it usually wants to be combined with a content animation), so")
        out.append("        # here is what each camera move corresponds to:")
        for m in camera["moves"]:
            parts = []
            shift = m.get("shift")
            if shift and any(abs(float(v)) > 1e-6 for v in shift):
                parts.append(f".shift({_vect3(shift)})")
            if abs(float(m.get("scale", 1.0)) - 1.0) > 1e-6:
                parts.append(f".scale({_py(m['scale'])})")
            out.append(
                f"        #   self.play(self.camera.frame.animate{''.join(parts)}, "
                f"run_time={_py(m.get('dur', 1.0))})"
            )

    if notes:
        out.append("")
        out.append("        # Timing notes from the spec normaliser:")
        for note in notes:
            out.append(f"        #   {note}")
    if not emitted_any:
        out.append("        self.wait()")
    tail = float(spec.get("duration", 0)) - last_time
    if tail > 0.05:
        out.append(f"        self.wait({_py(tail)})")
    out.append("")
    return "\n".join(out)


def write_scene(
    spec: dict, slug: str, dest: Path, source_name: str = "", class_slug: str | None = None
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(generate_scene(spec, slug, source_name, class_slug=class_slug))
    return dest
