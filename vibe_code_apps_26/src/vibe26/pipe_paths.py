"""Orthogonal SVG path helpers (axis-aligned segments only)."""

from __future__ import annotations

G = 8


def snap(v: float) -> float:
    return round(v / G) * G


def orth(*points: tuple[float, float]) -> str:
    if len(points) < 2:
        raise ValueError("need at least two points")
    parts = [f"M {points[0][0]:g} {points[0][1]:g}"]
    for x, y in points[1:]:
        parts.append(f"L {x:g} {y:g}")
    return " ".join(parts)