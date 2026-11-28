"""Export design values, fan/pump curves, and RDF-mapped timeseries."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .epw_validate import validate_epw_file
from .idf_builder import RUN_PERIOD_BEGIN
from .openfdd_roles import ROLE_UNITS_SI
from .rdf_model import PACKAGE_ROOT, RdfModel, load_rdf, terminal_inventory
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


# Pressure at a standard EnergyPlus system node is not an installed duct-static
# or differential-pressure transducer. VFD/valve commands also need controls data.
_NODE_VOLUME = "System Node Current Density Volume Flow Rate"
_ACME_OUTPUTS = {
    "discharge_air_temperature": ("VAV Sys 1 Outlet Node", "System Node Temperature"),
    "discharge_air_temperature_setpoint": ("VAV Sys 1 Outlet Node", "System Node Setpoint Temperature"),
    "discharge_air_volume_flow_rate": ("VAV Sys 1 Outlet Node", _NODE_VOLUME),
    "mixed_air_temperature": ("Mixed Air Node 1", "System Node Temperature"),
    "return_air_temperature": ("VAV Sys 1 Inlet Node", "System Node Temperature"),
    "outdoor_air_intake_temperature": ("Environment", "Site Outdoor Air Drybulb Temperature"),
    "supply_hot_water_temperature": ("HW Supply Outlet Node", "System Node Temperature"),
    "return_hot_water_temperature": ("HW Supply Inlet Node", "System Node Temperature"),
}


def _column_for_point(columns: dict[tuple[str, str], str], pt) -> str | None:
    zone, role = pt.energyplus_zone, pt.role
    if pt.energyplus_key and pt.energyplus_variable:
        key, variable = pt.energyplus_key, pt.energyplus_variable
    elif zone and role == "zone_air_temperature":
        key, variable = zone, "Zone Air Temperature"
    elif zone and role in {"discharge_air_volume_flow_rate", "terminal_unit_discharge_air_temperature"}:
        key = f"{zone} In Node"
        variable = _NODE_VOLUME if role == "discharge_air_volume_flow_rate" else "System Node Temperature"
    elif not zone and role in _ACME_OUTPUTS:
        key, variable = _ACME_OUTPUTS[role]
    else:
        return None
    return columns.get((key.upper(), variable.upper()))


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
    hw_sizing = {
        str(row["description"]).split("[", 1)[0].strip().lower(): row["value"]
        for row in inv.get("components", [])
        if row.get("name", "").upper() == "HW CIRC PUMP"
    }
    pump_flow = hw_sizing.get("design flow rate")
    return {
        "fans": [
            {
                "rdf_equipment": next(
                    (u for u, e in model.equipment.items() if e.brick_type == "RoofTop_AHU"),
                    model.building_uri,
                ),
                "name": "SUPPLY FAN 1",
                "design": {"design_flow_m3s": flow, "design_pressure_pa": pressure, "design_power_w": power},
                **curves,
            }
        ],
        "pumps": [_hw_pump_curve_placeholder(
            model, design_flow=pump_flow or 0.0118,
            design_head_pa=179_352 if pump_flow else 128_000,
            design_power_w=hw_sizing.get("design power consumption") or 850,
            provenance="Affinity estimate from ACME prototype pump inputs" if pump_flow
            else "Synthetic pump design",
        )],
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
    if not run_dir:
        return synthetic_day_minute(model, minutes=hours * 60 if hours <= 24 else hours)

    df = _read_eplus_csv(run_dir)
    if df is None or df.empty:
        raise ValueError("EnergyPlus run has no readable eplusout.csv")
    columns = {}
    for col in df.columns:
        match = re.fullmatch(r"([^:]+):(.+?)\s*\[[^]]*\]\s*\(TimeStep\)", col.strip(), re.I)
        if match:
            columns[tuple(part.strip().upper() for part in match.groups())] = col

    # ReadVars can include sizing or design-day rows. Our RunPeriod is the
    # configured weather day, and its end-of-timestep labels run 00:01–24:00.
    month, day, year = RUN_PERIOD_BEGIN
    date_col = next((col for col in df.columns if col.strip() == "Date/Time"), None)
    if date_col is None:
        raise ValueError("EnergyPlus CSV is missing Date/Time")
    frame = df.loc[df[date_col].str.match(rf"^\s*0?{month}/0?{day}\s", na=False)]
    start = datetime(year, month, day)
    offsets = []
    for value in frame[date_col]:
        hour, minute, second = map(int, value.split()[-1].split(":"))
        if second:
            raise ValueError("EnergyPlus timestep output contains sub-minute timestamps")
        offsets.append(hour * 60 + minute)
    if offsets != list(range(1, 1441)):
        raise ValueError("Expected one EnergyPlus record per minute for the configured weather day")

    frame = frame.iloc[:hours * 60]
    series_list = []
    for uri, pt in model.points.items():
        col = _column_for_point(columns, pt)
        if not col:
            continue
        values = pd.to_numeric(frame[col], errors="coerce").to_numpy(dtype=float)
        if not np.isfinite(values).all():
            raise ValueError(f"Missing numeric EnergyPlus samples for {col}")
        series_list.append({
            "rdf_point_uri": uri,
            "role": pt.role,
            "label": pt.label,
            "unit_si": ROLE_UNITS_SI.get(pt.role, ""),
            "energyplus_zone": pt.energyplus_zone,
            "energyplus_column": col,
            "values": values.tolist(),
        })
    if not series_list:
        raise ValueError("No RDF point bindings matched EnergyPlus timestep outputs")
    terminals = terminal_inventory(model)
    for terminal in terminals:
        outlet = terminal["outlet_node"]
        prefix = outlet.removesuffix(" In Node")
        for role, key, variable, unit in (
            ("discharge_air_volume_flow_rate", outlet, _NODE_VOLUME, "m³/s"),
            ("terminal_unit_discharge_air_temperature", outlet, "System Node Temperature", "°C"),
            ("reheat_water_flow", f"{prefix} Zone Coil Water In Node", _NODE_VOLUME, "m³/s"),
        ):
            col = columns.get((key.upper(), variable.upper()))
            if not col:
                raise ValueError(f"EnergyPlus output missing for {terminal['id']}: {key}: {variable}")
            values = pd.to_numeric(frame[col], errors="coerce").to_numpy(dtype=float)
            if not np.isfinite(values).all():
                raise ValueError(f"Missing numeric EnergyPlus samples for {col}")
            series_list.append({"terminal_id": terminal["id"], "role": role, "unit_si": unit,
                                "energyplus_column": col, "values": values.tolist()})

    for series in series_list:
        if series["role"] != "discharge_air_volume_flow_rate" or not series.get("energyplus_zone"):
            continue
        terminal_ids = {row["id"] for row in terminals if row["zone"] == series["energyplus_zone"]}
        flows = [s["values"] for s in series_list if s.get("terminal_id") in terminal_ids
                 and s["role"] == series["role"]]
        series["values"] = np.sum(flows, axis=0).tolist()
        series["label"] = f"{series['energyplus_zone']} total terminal airflow"
        del series["energyplus_column"]

    stamps = minute_timestamps(start + timedelta(minutes=1), count=len(frame))
    return {"interval_minutes": 1, "resolution": "minute", "timestamps": stamps, "series": series_list,
            "source": {"kind": "energyplus_native_minute"}}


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
        "claim": "ACME_TOPOLOGY_SURROGATE",
        "vav_zones": sorted({
            model.equipment[zone].energyplus_zone
            for terminal, zone in model.feeds
            if terminal in model.equipment and model.equipment[terminal].brick_type == "VAV_Box"
            and zone in model.equipment and model.equipment[zone].energyplus_zone
        }),
        "openfdd": {"release": "5.0.22", "roles_ref": "open-fdd@5.0.22"},
        "building": {
            "label": model.building_label,
            "floor_area_m2": model.floor_area_m2,
            "rdf_path": package_relpath(rdf_path or ACME_BUILDING_TTL),
        },
        "site_meta": model.site_metadata(),
        "terminal_inventory": terminal_inventory(model) if run_dir else [],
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