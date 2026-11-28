"""Parse EnergyPlus sizing inventory from eplusout.eio (+ optional eplustbl.csv).

Adapted from vibe_code_apps_20/wattlab/energyplus/sizing.py (screening subset).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping


def _to_float(token: str) -> float | None:
    token = (token or "").strip().strip('"')
    if not token:
        return None
    try:
        return float(token)
    except ValueError:
        return None


def _split_eio(line: str) -> list[str]:
    return [p.strip() for p in line.split(",")]


def _parse_eio(text: str) -> dict[str, list[dict[str, Any]]]:
    zones: list[dict[str, Any]] = []
    systems: list[dict[str, Any]] = []
    components: list[dict[str, Any]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("!"):
            continue
        if line.startswith("Zone Sizing Information"):
            parts = _split_eio(line)
            if len(parts) >= 7:
                zones.append(
                    {
                        "zone": parts[1],
                        "load_type": parts[2],
                        "calc_design_load_w": _to_float(parts[3]),
                        "user_design_load_w": _to_float(parts[4]),
                        "calc_design_air_flow_m3s": _to_float(parts[5]),
                        "user_design_air_flow_m3s": _to_float(parts[6]),
                    }
                )
        elif line.startswith("System Sizing Information"):
            parts = _split_eio(line)
            if len(parts) < 4:
                continue
            entry: dict[str, Any] = {"system": parts[1]}
            if len(parts) >= 7 and _to_float(parts[4]) is not None:
                entry.update(
                    {
                        "load_type": parts[2],
                        "peak_load_kind": parts[3],
                        "user_design_capacity_w": _to_float(parts[4]),
                        "calc_design_air_flow_m3s": _to_float(parts[5]),
                        "user_design_air_flow_m3s": _to_float(parts[6]),
                    }
                )
            else:
                entry["description"] = parts[2]
                entry["value"] = _to_float(parts[3])
            systems.append(entry)
        elif line.startswith("Component Sizing Information"):
            parts = _split_eio(line)
            if len(parts) >= 5:
                components.append(
                    {
                        "object_type": parts[1],
                        "name": parts[2],
                        "description": parts[3],
                        "value": _to_float(parts[4]),
                    }
                )
    return {"zones": zones, "systems": systems, "components": components}


def _simulation_failed(run_dir: Path, sim_returncode: int | None) -> bool:
    if sim_returncode is not None:
        return sim_returncode != 0
    end = run_dir / "eplusout.end"
    if end.is_file():
        text = end.read_text(encoding="utf-8", errors="replace")
        if "Completed Successfully" in text:
            return False
    err = run_dir / "eplusout.err"
    if err.is_file():
        text = err.read_text(encoding="utf-8", errors="replace")
        if "** Fatal  **" in text or "Program terminated" in text:
            return True
    return not (run_dir / "eplusout.eio").is_file()


def parse_sizing_inventory(run_dir: Path, *, sim_returncode: int | None = None) -> dict[str, Any]:
    run_dir = Path(run_dir)
    eio = run_dir / "eplusout.eio"
    inv: dict[str, Any] = {"status": "MISSING", "zones": [], "systems": [], "components": [], "tables": {}}
    if _simulation_failed(run_dir, sim_returncode):
        inv["status"] = "FAILED"
        return inv
    if not eio.is_file():
        return inv
    parsed = _parse_eio(eio.read_text(encoding="utf-8", errors="replace"))
    inv.update(parsed)
    has_sizing = bool(parsed["zones"] or parsed["systems"] or parsed["components"])
    inv["status"] = "PARSED" if has_sizing else "FAILED"
    tbl = run_dir / "eplustbl.csv"
    if tbl.is_file():
        inv["tables"]["raw_lines"] = sum(1 for _ in tbl.open(encoding="utf-8", errors="replace"))
    return inv


def fan_design_from_inventory(inv: Mapping[str, Any], fan_name: str) -> dict[str, float | None]:
    """Extract design flow (m3/s), pressure rise (Pa), power (W) for a named fan."""

    def find_component(fragments: tuple[str, ...]) -> float | None:
        want = fan_name.strip().lower()
        for comp in inv.get("components") or []:
            name = str(comp.get("name", "")).strip().lower()
            if name != want:
                continue
            desc = str(comp.get("description", "")).lower()
            if all(f in desc for f in fragments):
                val = comp.get("value")
                return float(val) if val is not None else None
        return None

    return {
        "design_flow_m3s": find_component(("user-specified", "maximum flow rate"))
        or find_component(("volume flow",)) or find_component(("maximum flow rate",)),
        "design_pressure_pa": find_component(("pressure rise",)),
        "design_power_w": find_component(("power",)),
    }


def equipment_curve_falling(
    design_flow_m3s: float,
    design_y: float,
    *,
    y_field: str,
    shutoff_ratio: float = 1.18,
    runout_ratio: float = 0.28,
    q_max_ratio: float = 1.12,
    points: int = 12,
) -> list[dict[str, float]]:
    """Pump/fan performance: head or ΔP falls as flow increases toward runout."""
    import numpy as np

    q_max = design_flow_m3s * q_max_ratio
    h0 = design_y * shutoff_ratio
    h_design = design_y
    a = (h0 - h_design) / (design_flow_m3s**2) if design_flow_m3s else 0.0
    flows = np.linspace(0.0, q_max, points)
    out: list[dict[str, float]] = []
    for q in flows:
        if q <= 0:
            y = h0
        else:
            y = max(design_y * runout_ratio, h0 - a * q * q)
        out.append({"flow_m3s": float(q), y_field: float(y)})
    return out


def system_curve_at_operating_point(
    equipment: list[dict[str, float]],
    operating_flow_m3s: float,
    *,
    y_key: str,
    static_fraction: float = 0.15,
    points: int = 12,
) -> list[dict[str, float]]:
    """Rising system curve through a realistic on-curve operating point."""
    y_op = curve_y_at(operating_flow_m3s, equipment, y_key)
    return quadratic_system_curve(
        operating_flow_m3s,
        y_op,
        y_field=y_key,
        static_fraction=static_fraction,
        points=points,
    )


def quadratic_system_curve(
    design_flow_m3s: float,
    design_y: float,
    *,
    y_field: str,
    static_fraction: float = 0.38,
    q_max_ratio: float = 1.12,
    points: int = 12,
) -> list[dict[str, float]]:
    """System curve H = H_static + k·Q² (or P_static + k·Q²)."""
    import numpy as np

    q_max = design_flow_m3s * q_max_ratio
    y_static = design_y * static_fraction
    k = (design_y - y_static) / (design_flow_m3s**2) if design_flow_m3s else 0.0
    flows = np.linspace(0.0, q_max, points)
    return [{"flow_m3s": float(q), y_field: float(y_static + k * q * q)} for q in flows]


def flow_vs_power_from_curve(
    flow_curve: list[dict[str, float]],
    design_power_w: float,
    *,
    y_key: str,
) -> list[dict[str, float]]:
    """Approximate shaft power ~ Q·Δp (scaled to design W at design point)."""
    if not flow_curve:
        return []
    design_q = max(p["flow_m3s"] for p in flow_curve)
    design_y = 0.0
    for p in flow_curve:
        if abs(p["flow_m3s"] - design_q) < 1e-9:
            design_y = p[y_key]
            break
    if design_y <= 0 or design_q <= 0:
        return [{"flow_m3s": p["flow_m3s"], "power_w": design_power_w} for p in flow_curve]
    scale = design_power_w / (design_q * design_y)
    return [
        {"flow_m3s": p["flow_m3s"], "power_w": float(max(0.0, scale * p["flow_m3s"] * p[y_key]))}
        for p in flow_curve
    ]


def fan_vfd_speed_families(
    base_flow_vs_pressure: list[dict[str, float]],
    *,
    speeds: tuple[float, ...] = (0.6, 0.8, 1.0),
) -> list[dict[str, Any]]:
    """Affinity-scaled fan curves at reduced VFD speed (Q∝N, ΔP∝N²)."""
    families: list[dict[str, Any]] = []
    for n in speeds:
        pts = [
            {
                "flow_m3s": float(p["flow_m3s"] * n),
                "pressure_pa": float(p["pressure_pa"] * n * n),
            }
            for p in base_flow_vs_pressure
        ]
        families.append({"speed_ratio": float(n), "flow_vs_pressure": pts})
    return families


def curve_is_falling_with_flow(curve: list[dict[str, float]], y_key: str) -> bool:
    if len(curve) < 2:
        return False
    ordered = sorted(curve, key=lambda p: p["flow_m3s"])
    ys = [p[y_key] for p in ordered]
    return ys[0] >= ys[-1] and (ys[0] - ys[-1]) > max(1.0, ys[0] * 0.05)


def curve_y_at(flow_m3s: float, curve: list[dict[str, float]], y_key: str) -> float:
    import numpy as np

    ordered = sorted(curve, key=lambda p: p["flow_m3s"])
    xs = [p["flow_m3s"] for p in ordered]
    ys = [p[y_key] for p in ordered]
    return float(np.interp(flow_m3s, xs, ys, left=ys[0], right=ys[-1]))


def operating_point_residual(
    operating_point: dict[str, float],
    equipment: list[dict[str, float]],
    system: list[dict[str, float]],
    *,
    y_key: str,
) -> float:
    """Relative |equipment - system| at Q_op (for tests)."""
    q = float(operating_point["flow_m3s"])
    y_eq = curve_y_at(q, equipment, y_key)
    y_sy = curve_y_at(q, system, y_key)
    ref = max(abs(y_sy), abs(y_eq), 1.0)
    return abs(y_eq - y_sy) / ref


def affinity_scale_curve(
    curve: list[dict[str, float]],
    speed_ratio: float,
    y_key: str,
) -> list[dict[str, float]]:
    """VFD / pump speed: Q∝N, ΔP or head∝N²."""
    n = max(0.15, min(1.05, float(speed_ratio)))
    return [
        {"flow_m3s": float(p["flow_m3s"] * n), y_key: float(p[y_key] * n * n)}
        for p in curve
    ]


def intersect_curves(
    equipment: list[dict[str, float]],
    system: list[dict[str, float]],
    *,
    y_key: str,
    samples: int = 256,
) -> dict[str, float] | None:
    """Operating point where equipment and system ΔP/head meet on a dense flow grid."""
    import numpy as np

    if not equipment or not system:
        return None
    eq = sorted(equipment, key=lambda p: p["flow_m3s"])
    sy = sorted(system, key=lambda p: p["flow_m3s"])
    q_lo = max(0.0, min(eq[0]["flow_m3s"], sy[0]["flow_m3s"]))
    q_hi = max(eq[-1]["flow_m3s"], sy[-1]["flow_m3s"])
    if q_hi <= q_lo:
        q_hi = q_lo + 1e-6
    qs = np.linspace(q_lo, q_hi, samples)
    eq_x = np.array([p["flow_m3s"] for p in eq])
    eq_y = np.array([p[y_key] for p in eq])
    sy_x = np.array([p["flow_m3s"] for p in sy])
    sy_y = np.array([p[y_key] for p in sy])
    eq_at = np.interp(qs, eq_x, eq_y, left=eq_y[0], right=eq_y[-1])
    sy_at = np.interp(qs, sy_x, sy_y, left=sy_y[0], right=sy_y[-1])
    diff = eq_at - sy_at
    cross_q = None
    cross_y = None
    for i in range(len(diff) - 1):
        if diff[i] == 0:
            cross_q, cross_y = float(qs[i]), float((eq_at[i] + sy_at[i]) / 2.0)
            break
        if diff[i] * diff[i + 1] < 0:
            t = abs(diff[i]) / (abs(diff[i]) + abs(diff[i + 1]))
            cross_q = float(qs[i] + t * (qs[i + 1] - qs[i]))
            cross_y = float(
                (
                    np.interp(cross_q, eq_x, eq_y)
                    + np.interp(cross_q, sy_x, sy_y)
                )
                / 2.0
            )
            break
    if cross_q is None:
        return None
    return {"flow_m3s": cross_q, y_key: cross_y}


def operating_point_from_curves(
    equipment: list[dict[str, float]],
    system: list[dict[str, float]],
    *,
    y_key: str,
    speed_ratio: float = 1.0,
) -> dict[str, float] | None:
    """Affinity-scale equipment to speed_ratio, then intersect with system curve."""
    scaled = affinity_scale_curve(equipment, speed_ratio, y_key) if speed_ratio < 0.999 else equipment
    op = intersect_curves(scaled, system, y_key=y_key)
    if not op:
        return None
    y = curve_y_at(op["flow_m3s"], scaled, y_key)
    return {**op, y_key: y, "speed_ratio": float(speed_ratio)}


def affinity_pump_curves(
    design_flow_m3s: float,
    design_head_pa: float,
    design_power_w: float,
    *,
    points: int = 12,
) -> dict[str, list[dict[str, float]]]:
    """HW pump: falling head curve, rising system curve, power vs flow."""
    flow_vs_head = equipment_curve_falling(
        design_flow_m3s,
        design_head_pa,
        y_field="head_pa",
        points=points,
    )
    flow_vs_power = flow_vs_power_from_curve(flow_vs_head, design_power_w, y_key="head_pa")
    system_curve = quadratic_system_curve(
        design_flow_m3s,
        design_head_pa,
        y_field="head_pa",
        static_fraction=0.15,
        points=points,
    )
    return {
        "flow_vs_head": flow_vs_head,
        "flow_vs_power": flow_vs_power,
        "system_curve": system_curve,
    }


def affinity_fan_curves(
    design_flow_m3s: float,
    design_pressure_pa: float,
    design_power_w: float,
    *,
    points: int = 12,
) -> dict[str, list[dict[str, float]]]:
    """Supply fan: falling ΔP curve, rising duct system curve, optional VFD families."""
    flow_vs_pressure = equipment_curve_falling(
        design_flow_m3s,
        design_pressure_pa,
        y_field="pressure_pa",
        shutoff_ratio=1.22,
        runout_ratio=0.25,
        points=points,
    )
    flow_vs_power = flow_vs_power_from_curve(flow_vs_pressure, design_power_w, y_key="pressure_pa")
    system_curve = quadratic_system_curve(
        design_flow_m3s,
        design_pressure_pa,
        y_field="pressure_pa",
        static_fraction=0.15,
        points=points,
    )
    return {
        "flow_vs_pressure": flow_vs_pressure,
        "flow_vs_power": flow_vs_power,
        "system_curve": system_curve,
        "vfd_speed_curves": fan_vfd_speed_families(flow_vs_pressure),
    }


def write_inventory_json(inv: Mapping[str, Any], dest: Path) -> None:
    dest.write_text(json.dumps(inv, indent=2), encoding="utf-8")