"""Export design values, fan/pump curves, and RDF-mapped timeseries."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .epw_validate import validate_epw_file
from .openfdd_roles import ROLE_UNITS_SI
from .rdf_model import PACKAGE_ROOT, RdfModel, load_rdf
from .sizing import (
    affinity_fan_curves,
    affinity_pump_curves,
    fan_design_from_inventory,
    parse_sizing_inventory,
)
from .timeseries_minute import minute_timestamps

DEFAULT_EPW = PACKAGE_ROOT / "assets" / "weather" / "generic_tmy_slice.epw"
ACME_BUILDING_TTL = PACKAGE_ROOT / "model" / "acme_building.ttl"


def package_relpath(path: Path | str) -> str:
    """Store paths relative to the package root for portable fixtures."""
    path = Path(path)
    if not path.is_absolute():
        return path.as_posix()
    try:
        return path.resolve().relative_to(PACKAGE_ROOT.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def resolve_package_path(path: str | Path) -> Path:
    path = Path(path)
    return path if path.is_absolute() else PACKAGE_ROOT / path


def resolve_epw_path(explicit: Path | str | None = None) -> Path:
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return p.resolve()
        raise FileNotFoundError(f"EPW not found: {p}")
    env = (os.environ.get("VIBE26_EPW") or "").strip()
    if env:
        p = Path(env)
        if p.is_file():
            return p.resolve()
        raise FileNotFoundError(f"VIBE26_EPW not found: {p}")
    if not DEFAULT_EPW.is_file():
        raise FileNotFoundError(f"Bundled EPW missing: {DEFAULT_EPW}")
    validate_epw_file(DEFAULT_EPW)
    return DEFAULT_EPW.resolve()


def _read_eplus_csv(run_dir: Path) -> pd.DataFrame | None:
    csv_path = run_dir / "eplusout.csv"
    if not csv_path.is_file():
        return None
    try:
        return pd.read_csv(csv_path)
    except Exception:
        return None


def _column_for_point(df: pd.DataFrame, pt) -> str | None:
    zone = pt.energyplus_zone
    key = pt.energyplus_key
    var = pt.energyplus_variable
    for col in df.columns:
        cl = col.lower()
        if var and var.lower().replace(" ", "") not in cl.replace(" ", ""):
            continue
        if key and key.lower() not in cl:
            continue
        if zone and zone.lower() not in cl:
            continue
        return col
    if zone:
        for col in df.columns:
            if zone.lower() in col.lower() and "zone air temperature" in col.lower():
                return col
    return None


def _pid_bindings_from_model(model: RdfModel) -> list[dict[str, str]]:
    """Map P&ID live-value elements to Open-FDD role ids (data-driven)."""
    role_to_pid = {
        "outdoor_air_intake_temperature": "pid-OA",
        "mixed_air_temperature": "pid-MAT",
        "discharge_air_temperature": "pid-DAT",
        "discharge_air_static_pressure": "pid-SAP",
        "supply_fan_command": "pid-FAN",
        "chilled_water_pump_command": "pid-PUMP",
        "boiler_operating_status": "pid-BOILER",
    }
    out: list[dict[str, str]] = []
    for role, el_id in role_to_pid.items():
        out.append({"element_id": el_id, "role": role, "unit_kind": "temp" if "temperature" in role else "other"})
    return out


def build_curves(inv: dict[str, Any], model: RdfModel) -> dict[str, Any]:
    design = fan_design_from_inventory(inv, "SUPPLY FAN 1")
    flow = design.get("design_flow_m3s") or 2.5
    pressure = design.get("design_pressure_pa") or 600.0
    power = design.get("design_power_w") or 4500.0
    curves = affinity_fan_curves(flow, pressure, power)
    return {
        "fans": [
            {
                "rdf_equipment": next(
                    (u for u, e in model.equipment.items() if e.brick_type == "RoofTop_AHU"),
                    model.building_uri,
                ),
                "name": "SUPPLY FAN 1",
                "design": design,
                **curves,
            }
        ],
        "pumps": [_hw_pump_curve_placeholder(model, design_flow=0.0118, design_head_pa=128_000, design_power_w=850)],
    }


def _hw_pump_curve_placeholder(
    model: RdfModel,
    *,
    design_flow: float,
    design_head_pa: float,
    design_power_w: float,
    provenance: str = "EnergyPlus default (autosized placeholder)",
) -> dict[str, Any]:
    curves = affinity_pump_curves(design_flow, design_head_pa, design_power_w)
    pump_uri = next(
        (u for u, e in model.equipment.items() if e.brick_type == "Pump"),
        model.building_uri,
    )
    return {
        "rdf_equipment": pump_uri,
        "name": "ACME HW secondary pump",
        "provenance": provenance,
        "design": {
            "design_flow_m3s": design_flow,
            "design_head_pa": design_head_pa,
            "design_power_w": design_power_w,
        },
        **curves,
    }


def extract_timeseries(run_dir: Path | None, model: RdfModel, *, hours: int = 168) -> dict[str, Any]:
    interval_min = 60
    if run_dir and (run_dir / "eplusout.csv").is_file():
        df = _read_eplus_csv(run_dir)
        series_list: list[dict[str, Any]] = []
        if df is not None:
            for uri, pt in model.points.items():
                col = _column_for_point(df, pt)
                if not col:
                    continue
                values: list[float] = []
                for x in df[col].tolist()[:hours]:
                    try:
                        values.append(float(x))
                    except (TypeError, ValueError):
                        continue
                if not values:
                    continue
                series_list.append(
                    {
                        "rdf_point_uri": uri,
                        "role": pt.role,
                        "label": pt.label,
                        "unit_si": ROLE_UNITS_SI.get(pt.role, ""),
                        "energyplus_column": col,
                        "values": values,
                    }
                )
        if series_list:
            start = datetime(2026, 1, 14, 0, 0, 0)
            stamps = [(start + timedelta(hours=i)).isoformat(timespec="minutes") for i in range(len(series_list[0]["values"]))]
            return {"interval_minutes": interval_min, "timestamps": stamps, "series": series_list}
    return synthetic_day_minute(model, minutes=hours * 60 if hours <= 24 else hours)


def synthetic_day_minute(model: RdfModel, *, minutes: int = 1440) -> dict[str, Any]:
    """Deterministic one-day fixture at 1-minute resolution (CI-friendly)."""
    t = np.arange(minutes)
    oa = 5.0 + 8.0 * np.sin(2 * np.pi * (t - 14 * 60) / (24 * 60))
    dat_sp = 12.8
    dat = dat_sp + 0.35 * np.sin(2 * np.pi * t / (6 * 60))
    sap = 800.0 + 120.0 * np.sin(2 * np.pi * (t - 8 * 60) / (24 * 60))
    flow = 2.4 + 0.35 * np.sin(2 * np.pi * (t - 10 * 60) / (24 * 60))
    stamps = minute_timestamps(datetime(2026, 1, 14, 0, 0), count=minutes, interval_minutes=1)

    mat = 0.35 * oa + 0.65 * (oa + 11.0)
    fan_cmd = (flow / 2.8).tolist()
    by_role: dict[str, list[float]] = {
        "discharge_air_temperature": dat.tolist(),
        "discharge_air_temperature_setpoint": [dat_sp] * minutes,
        "discharge_air_static_pressure": sap.tolist(),
        "discharge_air_volume_flow_rate": flow.tolist(),
        "supply_fan_command": fan_cmd,
        "supply_fan_operating_status": [1.0 if f > 0.05 else 0.0 for f in fan_cmd],
        "outdoor_air_intake_damper_position": (np.clip(flow / 2.8 * 22.0, 0, 100)).tolist(),
        "mixed_air_temperature": mat.tolist(),
        "return_air_temperature": (oa + 11.0).tolist(),
        "outdoor_air_intake_temperature": oa.tolist(),
    }

    zones = ["SPACE1-1", "SPACE2-1", "SPACE3-1", "SPACE4-1", "SPACE5-1"]
    for i, zn in enumerate(zones):
        offset = 21.5 + 0.4 * np.sin(2 * np.pi * (t + i * 3 * 60) / (24 * 60))
        by_role[f"zone:{zn}"] = offset.tolist()
        by_role[f"vav_flow:{zn}"] = (0.35 + 0.08 * np.sin(2 * np.pi * (t + i * 60) / (24 * 60))).tolist()

    series: list[dict[str, Any]] = []
    for uri, pt in model.points.items():
        values = None
        if pt.energyplus_zone and pt.role == "zone_air_temperature":
            values = by_role.get(f"zone:{pt.energyplus_zone}")
        elif pt.energyplus_zone and pt.role == "discharge_air_volume_flow_rate":
            values = by_role.get(f"vav_flow:{pt.energyplus_zone}")
        elif pt.role in by_role and not pt.energyplus_zone:
            values = by_role[pt.role]
        elif pt.role == "terminal_unit_discharge_air_temperature" and pt.energyplus_zone:
            values = (np.array(dat) - 1.5).tolist()
        elif pt.role == "terminal_unit_heating_valve_position_command":
            values = (20.0 + 30.0 * np.sin(2 * np.pi * (t - 6 * 60) / (24 * 60))).tolist()
        if values is None:
            continue
        series.append(
            {
                "rdf_point_uri": uri,
                "role": pt.role,
                "label": pt.label,
                "unit_si": ROLE_UNITS_SI.get(pt.role, ""),
                "energyplus_zone": pt.energyplus_zone or None,
                "values": values[:minutes],
            }
        )
    return {"interval_minutes": 1, "resolution": "minute", "timestamps": stamps, "series": series}


def build_lab_bundle(
    run_dir: Path | None,
    *,
    rdf_path: Path | None = None,
) -> dict[str, Any]:
    model = load_rdf(rdf_path)
    inv = parse_sizing_inventory(run_dir) if run_dir else {"status": "FIXTURE", "zones": [], "systems": [], "components": []}
    if inv.get("status") == "MISSING":
        inv = {
            "status": "FIXTURE",
            "zones": [
                {"zone": "SPACE1-1", "user_design_air_flow_m3s": 0.42},
                {"zone": "SPACE2-1", "user_design_air_flow_m3s": 0.38},
            ],
            "systems": [{"system": "VAV Sys 1", "user_design_air_flow_m3s": 2.55}],
            "components": [
                {"object_type": "Fan:VariableVolume", "name": "SUPPLY FAN 1", "description": "Design Size Maximum Flow Rate", "value": 2.55},
                {"object_type": "Fan:VariableVolume", "name": "SUPPLY FAN 1", "description": "Design Size Pressure Rise", "value": 620},
                {"object_type": "Fan:VariableVolume", "name": "SUPPLY FAN 1", "description": "Design Electric Power Consumption", "value": 4800},
            ],
        }
    return {
        "version": "1",
        "claim": "CONCEPTUAL_VAV_PROTOTYPE_V1",
        "openfdd": {"release": "5.0.22", "roles_ref": "open-fdd@5.0.22"},
        "building": {
            "label": model.building_label,
            "floor_area_m2": model.floor_area_m2,
            "rdf_path": package_relpath(rdf_path or ACME_BUILDING_TTL),
        },
        "site_meta": model.site_metadata(),
        "equipment_tree": model.equipment_tree(),
        "pid_bindings": _pid_bindings_from_model(model),
        "sizing_inventory": inv,
        "design_values": {
            "ahu_supply_fan_design_m3s": fan_design_from_inventory(inv, "SUPPLY FAN 1").get("design_flow_m3s") or 2.55,
            "discharge_air_temp_sp_c": 12.8,
            "static_pressure_reset_enabled": True,
            "economizer_enabled": True,
        },
        "curves": build_curves(inv, model),
        "timeseries": extract_timeseries(run_dir, model),
    }


def write_lab_bundle(bundle: dict[str, Any], dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(bundle, indent=2), encoding="utf-8")


def load_lab_bundle(path: Path | None = None) -> dict[str, Any]:
    path = path or (PACKAGE_ROOT / "fixtures" / "lab_bundle.json")
    return json.loads(path.read_text(encoding="utf-8"))