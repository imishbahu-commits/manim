"""Spec normalisation, shared by the preview renderer and the code generator.

Both consumers have to agree on what a spec means, or the preview you watch and
the scene you render describe different animations. The rule that matters: a
cue does not exist before its entrance, so a move scheduled earlier than that
cannot run. Rather than silently dropping it, it is pulled forward to the
entrance -- and flagged, so the UI can say so.
"""

from __future__ import annotations

import copy

EXIT_DEFAULTS = {"t": None, "dur": 0.5, "anim": "fade"}


def duration(spec: dict) -> float:
    """How long the spec runs, in seconds."""
    if spec.get("duration"):
        return float(spec["duration"])
    end = 0.0
    for cue in spec.get("cues", []):
        exit_ = cue.get("exit") or {}
        end = max(end, float(exit_.get("t") or 0.0) + float(exit_.get("dur") or 0.0))
        for move in cue.get("moves", []) or []:
            end = max(end, float(move["t"]) + float(move.get("dur", 1.0)))
        enter = cue.get("enter") or {}
        end = max(end, float(enter.get("t", 0.0)) + float(enter.get("dur", 0.5)))
    for move in (spec.get("camera") or {}).get("moves", []) or []:
        end = max(end, float(move["t"]) + float(move.get("dur", 1.0)))
    return end if end > 0 else 5.0


def normalize(spec: dict) -> dict:
    """Return a copy of the spec with timing made self-consistent.

    - a move that starts before its cue's entrance is pulled to the entrance
    - an exit before the entrance is pushed to the entrance
    - cues with no exit keep everything on screen to the end
    """
    spec = copy.deepcopy(spec)
    total = duration(spec)
    for cue in spec.get("cues", []):
        enter = cue.setdefault("enter", {})
        t_in = float(enter.get("t", 0.0))
        clamped: list[str] = []

        for move in cue.get("moves", []) or []:
            if float(move["t"]) < t_in:
                clamped.append(f"move at t={move['t']} pulled to the entrance at t={t_in}")
                move["t"] = t_in

        exit_ = cue.get("exit")
        if exit_:
            if exit_.get("t") is None:
                exit_["t"] = total
            if float(exit_["t"]) < t_in:
                clamped.append(f"exit at t={exit_['t']} pushed to the entrance at t={t_in}")
                exit_["t"] = t_in
        # no exit at all means the cue stays on screen until the end; do not
        # invent one, or every cue would grow a pointless cleanup at the tail

        if clamped:
            cue["_clamped"] = clamped
    return spec


def issues(spec: dict) -> list[str]:
    """Human-readable notes about anything normalize had to fix."""
    out = []
    for cue in normalize(spec).get("cues", []):
        for note in cue.get("_clamped", []) or []:
            out.append(f"{cue.get('id', '?')}: {note}")
    return out
