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
        if line.startswith("!"):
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


def parse_sizing_inventory(run_dir: Path) -> dict[str, Any]:
    run_dir = Path(run_dir)
    eio = run_dir / "eplusout.eio"
    inv: dict[str, Any] = {"status": "MISSING", "zones": [], "systems": [], "components": [], "tables": {}}
    if eio.is_file():
        inv.update(_parse_eio(eio.read_text(encoding="utf-8", errors="replace")))
        inv["status"] = "PARSED"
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
        "design_flow_m3s": find_component(("volume flow",)),
        "design_pressure_pa": find_component(("pressure rise",)),
        "design_power_w": find_component(("power",)),
    }


def affinity_pump_curves(
    design_flow_m3s: float,
    design_head_pa: float,
    design_power_w: float,
    *,
    points: int = 11,
) -> dict[str, list[dict[str, float]]]:
    """Synthetic HW pump curves (head vs flow) from design point."""
    import numpy as np

    ratios = np.linspace(0.35, 1.05, points)
    flow_vs_head: list[dict[str, float]] = []
    flow_vs_power: list[dict[str, float]] = []
    for r in ratios:
        flow = design_flow_m3s * r
        head = design_head_pa * (r**2)
        power = design_power_w * (r**3)
        flow_vs_head.append({"flow_m3s": float(flow), "head_pa": float(head)})
        flow_vs_power.append({"flow_m3s": float(flow), "power_w": float(power)})
    return {"flow_vs_head": flow_vs_head, "flow_vs_power": flow_vs_power}


def affinity_fan_curves(
    design_flow_m3s: float,
    design_pressure_pa: float,
    design_power_w: float,
    *,
    points: int = 11,
) -> dict[str, list[dict[str, float]]]:
    """Synthetic fan curves from design point using affinity laws."""
    import numpy as np

    ratios = np.linspace(0.4, 1.05, points)
    flow_vs_pressure: list[dict[str, float]] = []
    flow_vs_power: list[dict[str, float]] = []
    for r in ratios:
        flow = design_flow_m3s * r
        pressure = design_pressure_pa * (r**2)
        power = design_power_w * (r**3)
        flow_vs_pressure.append({"flow_m3s": float(flow), "pressure_pa": float(pressure)})
        flow_vs_power.append({"flow_m3s": float(flow), "power_w": float(power)})
    return {"flow_vs_pressure": flow_vs_pressure, "flow_vs_power": flow_vs_power}


def write_inventory_json(inv: Mapping[str, Any], dest: Path) -> None:
    dest.write_text(json.dumps(inv, indent=2), encoding="utf-8")