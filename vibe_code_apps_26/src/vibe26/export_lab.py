"""Export design values, fan/pump curves, and RDF-mapped timeseries."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .rdf_model import PACKAGE_ROOT, RdfModel, load_rdf
from .sizing import affinity_fan_curves, fan_design_from_inventory, parse_sizing_inventory

DEFAULT_EPW = PACKAGE_ROOT / "assets" / "weather" / "generic_tmy_slice.epw"

ROLE_UNITS_SI = {
    "ahu_supply_fan_speed": "1",
    "ahu_discharge_air_temp": "°C",
    "ahu_supply_air_flow": "m³/s",
    "ahu_static_pressure": "Pa",
    "ahu_outdoor_air_flow": "m³/s",
    "ahu_discharge_air_temp_sp": "°C",
    "vav_discharge_air_flow": "m³/s",
    "vav_discharge_air_temp": "°C",
    "vav_reheat_valve": "%",
    "zone_air_temp": "°C",
}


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
                "system_curve": [
                    {"flow_m3s": flow * r, "pressure_pa": pressure * (0.55 + 0.45 * r * r)}
                    for r in np.linspace(0.4, 1.05, 11)
                ],
            }
        ],
        "pumps": [],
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
                values = [float(x) for x in df[col].tolist()[:hours]]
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
    return synthetic_week(model, hours=hours)


def synthetic_week(model: RdfModel, *, hours: int = 168) -> dict[str, Any]:
    """Deterministic fixture-friendly week (no EnergyPlus required)."""
    t = np.arange(hours)
    oa = 5.0 + 8.0 * np.sin(2 * np.pi * (t - 14) / 24)
    dat_sp = 12.8
    dat = dat_sp + 0.35 * np.sin(2 * np.pi * t / 6)
    sap = 800.0 + 120.0 * np.sin(2 * np.pi * (t - 8) / 24)
    flow = 2.4 + 0.35 * np.sin(2 * np.pi * (t - 10) / 24)
    stamps = [(datetime(2026, 1, 14) + timedelta(hours=i)).isoformat(timespec="minutes") for i in range(hours)]

    mat = 0.35 * oa + 0.65 * (oa + 11.0)
    by_role: dict[str, list[float]] = {
        "ahu_discharge_air_temp": dat.tolist(),
        "ahu_discharge_air_temp_sp": [dat_sp] * hours,
        "ahu_static_pressure": sap.tolist(),
        "ahu_supply_air_flow": flow.tolist(),
        "ahu_supply_fan_speed": (flow / 2.8 * 100.0).tolist(),
        "ahu_outdoor_air_flow": (flow * 0.22).tolist(),
        "mixed_air_temp": mat.tolist(),
        "return_air_temp": (oa + 11.0).tolist(),
    }

    zones = ["SPACE1-1", "SPACE2-1", "SPACE3-1", "SPACE4-1", "SPACE5-1"]
    for i, zn in enumerate(zones):
        offset = 21.5 + 0.4 * np.sin(2 * np.pi * (t + i * 3) / 24)
        by_role[f"zone:{zn}"] = offset.tolist()
        by_role[f"vav_flow:{zn}"] = (0.35 + 0.08 * np.sin(2 * np.pi * (t + i) / 24)).tolist()

    series: list[dict[str, Any]] = []
    for uri, pt in model.points.items():
        values = None
        if pt.role in by_role:
            values = by_role[pt.role]
        elif pt.role == "vav_discharge_air_flow" and pt.energyplus_zone:
            values = by_role.get(f"vav_flow:{pt.energyplus_zone}")
        elif pt.role == "zone_air_temp" and pt.energyplus_zone:
            values = by_role.get(f"zone:{pt.energyplus_zone}")
        elif pt.role == "vav_discharge_air_temp":
            values = (np.array(dat) - 1.5).tolist()
        elif pt.role == "vav_reheat_valve":
            values = (20.0 + 30.0 * np.sin(2 * np.pi * (t - 6) / 24)).tolist()
        if values is None:
            continue
        series.append(
            {
                "rdf_point_uri": uri,
                "role": pt.role,
                "label": pt.label,
                "unit_si": ROLE_UNITS_SI.get(pt.role, ""),
                "values": values[:hours],
            }
        )
    series.append(
        {
            "rdf_point_uri": "ex:ambient",
            "role": "outdoor_air_temp",
            "label": "Outdoor air",
            "unit_si": "°C",
            "values": oa.tolist()[:hours],
        }
    )
    return {"interval_minutes": 60, "timestamps": stamps, "series": series}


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
        "building": {
            "label": model.building_label,
            "floor_area_m2": model.floor_area_m2,
            "rdf_path": str(rdf_path or PACKAGE_ROOT / "assets" / "office_generic_sample.ttl"),
        },
        "equipment_tree": model.equipment_tree(),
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