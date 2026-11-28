"""Map Alfalfa generic-office EnergyPlus outputs onto the Vibe 26 RDF lab bundle."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from .export_lab import _hw_pump_curve_placeholder, build_lab_bundle, write_lab_bundle
from .openfdd_roles import ROLE_UNITS_SI
from .rdf_model import PACKAGE_ROOT, RdfModel, load_rdf
from .sim_engine import DEFAULT_ZONE_MODULATORS
from .sizing import affinity_fan_curves, affinity_pump_curves, curve_is_falling_with_flow
from .timeseries_minute import epw_hourly_to_minutes, minute_timestamps, upsample_linear

FIXTURES = PACKAGE_ROOT / "fixtures"
DEFAULT_DESIGN = FIXTURES / "alfalfa_design_values.json"
DEFAULT_POINTS = FIXTURES / "alfalfa_point_list.json"

# Alfalfa IDF zone tags → 5Zone-style names used in vibe26 RDF sample.
ZONE_EP_TO_PROTOTYPE: dict[str, str] = {
    "ZONE-F1-NORTH": "SPACE1-1",
    "ZONE-F1-EAST": "SPACE2-1",
    "ZONE-F1-CORE": "SPACE3-1",
    "ZONE-F2-NORTH": "SPACE4-1",
    "ZONE-F2-EAST": "SPACE5-1",
    "ZONE-F2-CORE": "SPACE5-1",
    "ZONE-F1-SOUTH": "SPACE3-1",
    "ZONE-F1-WEST": "SPACE2-1",
    "ZONE-F2-SOUTH": "SPACE5-1",
    "ZONE-F2-WEST": "SPACE4-1",
}

# Alfalfa worker `role_id` slugs → Open-FDD rule-input role ids (open-fdd release/5.0.22).
ALFALFA_ROLE_TO_OPENFDD: dict[str, str] = {
    "ahu-supply-air-temp": "discharge_air_temperature",
    "ahu-mixed-air-temp": "mixed_air_temperature",
    "ahu-return-air-temp": "return_air_temperature",
    "ahu-outdoor-air-temp": "outdoor_air_intake_temperature",
    "ahu-dat-setpoint": "discharge_air_temperature_setpoint",
    "ahu-duct-static-pressure": "discharge_air_static_pressure",
    "ahu-fan-speed": "supply_fan_command",
    "vav-airflow": "discharge_air_volume_flow_rate",
    "vav-zone-temp": "zone_air_temperature",
}

# Alfalfa SQL exports node mass flow with an internal scale; divide by 1e6 for m³/s replay.
MASS_FLOW_TO_M3S = 1.0 / 1_000_000.0


def _annual_period(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT EnvironmentPeriodIndex FROM EnvironmentPeriods WHERE EnvironmentType=3 ORDER BY EnvironmentPeriodIndex DESC LIMIT 1"
    ).fetchone()
    if not row:
        raise RuntimeError("no annual environment period in eplusout.sql")
    return int(row[0])


def _sql_timestep_series(
    conn: sqlite3.Connection,
    *,
    period_id: int,
    name: str,
    key: str,
    month: int = 1,
    day_start: int = 6,
    day_end: int = 6,
) -> list[float]:
    """EnergyPlus zone/system timestep values ordered in simulation time."""
    rows = conn.execute(
        """
        SELECT r.Value
        FROM ReportData r
        JOIN ReportDataDictionary d ON r.ReportDataDictionaryIndex = d.ReportDataDictionaryIndex
        JOIN Time t ON r.TimeIndex = t.TimeIndex
        WHERE t.EnvironmentPeriodIndex = ?
          AND COALESCE(t.WarmupFlag, 0) = 0
          AND t.Month = ? AND t.Day BETWEEN ? AND ?
          AND d.Name = ? AND d.KeyValue = ?
        ORDER BY t.TimeIndex
        """,
        (period_id, month, day_start, day_end, name, key),
    ).fetchall()
    return [float(v) for (v,) in rows]


def _read_epw_drybulb_day(epw_path: Path, *, month: int = 1, day: int = 6) -> list[float]:
    hourly: list[float] = []
    for line in epw_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line or not line[0].isdigit():
            continue
        parts = line.split(",")
        if len(parts) < 8:
            continue
        try:
            mo, dy = int(parts[1]), int(parts[2])
        except ValueError:
            continue
        if mo != month or dy != day:
            continue
        try:
            hourly.append(float(parts[6]))
        except ValueError:
            continue
        if len(hourly) >= 24:
            break
    return hourly


def _fan_curve_from_design(design_path: Path) -> tuple[float, float, float, list[dict[str, float]]]:
    doc = json.loads(design_path.read_text(encoding="utf-8"))
    ahu = next((a for a in doc.get("ahus", []) if a.get("id") == "ahu-1"), doc.get("ahus", [{}])[0])
    flow = float((ahu.get("design_supply_airflow_m3_s") or {}).get("value") or 2.485)
    fan_meta = next((f for f in doc.get("curves", {}).get("fans", []) if "ahu-1" in f.get("fan_id", "").lower()), None)
    curve_pts = fan_meta.get("curve_points", []) if fan_meta else []
    design_p = 600.0
    design_w = 4800.0
    if curve_pts:
        design_p = float((curve_pts[-1].get("pressure_pa") or {}).get("value") or design_p)
        design_w = float((curve_pts[-1].get("power_w") or {}).get("value") or design_w)
    affinity = affinity_fan_curves(flow, design_p, design_w)
    flow_vs_pressure: list[dict[str, float]] = []
    if curve_pts:
        for pt in curve_pts:
            q = float((pt.get("flow_m3_s") or {}).get("value") or 0.0)
            p = float((pt.get("pressure_pa") or {}).get("value") or 0.0)
            if q > 0 or p > 0:
                flow_vs_pressure.append({"flow_m3s": q, "pressure_pa": p})
        flow_vs_pressure.sort(key=lambda row: row["flow_m3s"])
        if not curve_is_falling_with_flow(flow_vs_pressure, "pressure_pa"):
            flow_vs_pressure = affinity["flow_vs_pressure"]
    else:
        flow_vs_pressure = affinity["flow_vs_pressure"]
    return flow, design_p, design_w, flow_vs_pressure


def _pressure_from_curve(flow_m3s: float, curve: list[dict[str, float]]) -> float:
    if not curve:
        return 400.0
    xs = [p["flow_m3s"] for p in curve]
    ys = [p["pressure_pa"] for p in curve]
    return float(np.interp(flow_m3s, xs, ys))


def extract_timeseries_from_run(
    run_dir: Path,
    model: RdfModel,
    *,
    minutes: int = 1440,
    month: int = 1,
    day_start: int = 6,
    day_end: int = 6,
) -> dict[str, Any]:
    sql_path = run_dir / "eplusout.sql"
    if not sql_path.is_file():
        raise FileNotFoundError(sql_path)

    epw_candidates = [
        run_dir.parent / "weather.epw",
        Path("/tmp/EnergyPlus-24.2.0-e7ecb2d53b-Linux-Ubuntu22.04-x86_64/WeatherData/USA_IL_Chicago-OHare.Intl.AP.725300_TMY3.epw"),
        PACKAGE_ROOT / "assets" / "weather" / "generic_tmy_slice.epw",
    ]
    epw_path = next((p for p in epw_candidates if p.is_file()), epw_candidates[-1])

    design_flow, _dp, _dw, fvp = _fan_curve_from_design(DEFAULT_DESIGN)

    def to_minute(raw: list[float]) -> list[float]:
        return upsample_linear(raw, target_len=minutes)

    with sqlite3.connect(sql_path) as conn:
        period_id = _annual_period(conn)

        def ts(name: str, key: str) -> list[float]:
            return to_minute(_sql_timestep_series(
                conn, period_id=period_id, name=name, key=key, month=month, day_start=day_start, day_end=day_end
            ))

        dat = ts("System Node Temperature", "AHU-1 PACKAGEDVAV SUPPLY FAN OUTLET")
        mat = ts("System Node Temperature", "AHU-1 PACKAGEDVAV MIXED AIR OUTLET")
        rat = ts("System Node Temperature", "AHU-1 PACKAGEDVAV RETURN AIR OUTLET")
        dat_sp = ts("Zone Thermostat Cooling Setpoint Temperature", "ZONE-F1-CORE")
        oa_frac = ts("Air System Outdoor Air Flow Fraction", "AHU-1 PACKAGEDVAV")
        trunk_raw = ts("System Node Mass Flow Rate", "AHU-1 PACKAGEDVAV SUPPLY FAN OUTLET")

    supply_m3_s = [v * MASS_FLOW_TO_M3S for v in trunk_raw]
    fan_cmd = [min(1.2, max(0.0, f / max(design_flow, 0.01))) for f in supply_m3_s]
    static_pa = [_pressure_from_curve(f, fvp) for f in supply_m3_s]
    outdoor = epw_hourly_to_minutes(_read_epw_drybulb_day(epw_path, month=month, day=day_start), minutes=minutes)

    supply_m3_s = [
        max(0.25 * design_flow, design_flow * (0.62 + 0.38 * min(1.0, frac / 0.35)))
        for frac in oa_frac
    ]
    oa_damper_pct = [min(100.0, max(0.0, frac / 0.35 * 100.0)) for frac in oa_frac]

    by_role: dict[str, list[float]] = {
        "discharge_air_temperature": dat,
        "mixed_air_temperature": mat,
        "return_air_temperature": rat,
        "outdoor_air_intake_temperature": outdoor,
        "discharge_air_temperature_setpoint": dat_sp,
        "discharge_air_volume_flow_rate": supply_m3_s,
        "outdoor_air_intake_damper_position": oa_damper_pct,
        "supply_fan_command": fan_cmd,
        "supply_fan_operating_status": [1.0 if c > 0.05 else 0.0 for c in fan_cmd],
        "discharge_air_static_pressure": static_pa,
    }

    with sqlite3.connect(sql_path) as conn:
        period_id = _annual_period(conn)
        for zone_tag, proto in ZONE_EP_TO_PROTOTYPE.items():
            zt = to_minute(
                _sql_timestep_series(
                    conn,
                    period_id=period_id,
                    name="Zone Mean Air Temperature",
                    key=zone_tag,
                    month=month,
                    day_start=day_start,
                    day_end=day_end,
                )
            )
            vf = to_minute(
                _sql_timestep_series(
                    conn,
                    period_id=period_id,
                    name="System Node Mass Flow Rate",
                    key=f"{zone_tag} DAMPER OUTLET",
                    month=month,
                    day_start=day_start,
                    day_end=day_end,
                )
            )
            by_role[f"zone:{proto}"] = zt
            by_role[f"vav_flow:{proto}"] = [v * MASS_FLOW_TO_M3S for v in vf]

    stamps = minute_timestamps(datetime(2017, month, day_start), count=minutes, interval_minutes=1)
    series: list[dict[str, Any]] = []
    for uri, pt in model.points.items():
        values = None
        if pt.role in by_role:
            values = by_role[pt.role]
        elif pt.role == "discharge_air_volume_flow_rate" and pt.energyplus_zone:
            values = by_role.get(f"vav_flow:{pt.energyplus_zone}")
        elif pt.role == "zone_air_temperature" and pt.energyplus_zone:
            values = by_role.get(f"zone:{pt.energyplus_zone}")
        elif pt.role == "terminal_unit_discharge_air_temperature":
            base = by_role.get("discharge_air_temperature")
            values = [(v - 1.5) for v in base] if base else None
        elif pt.role == "terminal_unit_heating_valve_position_command":
            values = [max(0.0, min(100.0, (22.0 - z) * 8.0)) for z in by_role.get(f"zone:{pt.energyplus_zone or 'SPACE3-1'}", [22.0] * minutes)]
        if values is None:
            continue
        series.append(
            {
                "rdf_point_uri": uri,
                "role": pt.role,
                "label": pt.label,
                "unit_si": ROLE_UNITS_SI.get(pt.role, ""),
                "energyplus_zone": pt.energyplus_zone or None,
                "energyplus_source": "alfalfa/generic_two_story_office_vav PR16",
                "values": values[:minutes],
            }
        )
    return {
        "interval_minutes": 1,
        "resolution": "minute",
        "timestamps": stamps,
        "series": series,
        "source": {
            "energyplus_run": str(run_dir),
            "alfalfa_branch": "cursor/generic-office-vav-idf-b585",
            "alfalfa_pr": 16,
            "representative_period": f"2017-{month:02d}-{day_start:02d} ({minutes} min)",
            "eplus_timestep_note": "Upsampled from SQL zone timesteps to 1 min for replay; regenerate IDF with 60 timesteps/hour for native 1-min output.",
        },
    }


def build_curves_from_alfalfa(model: RdfModel, design_path: Path = DEFAULT_DESIGN) -> dict[str, Any]:
    flow, design_p, design_w, flow_vs_pressure = _fan_curve_from_design(design_path)
    affinity = affinity_fan_curves(flow, design_p, design_w)
    ahu_uri = next((u for u, e in model.equipment.items() if e.brick_type == "RoofTop_AHU"), model.building_uri)
    if not flow_vs_pressure:
        flow_vs_pressure = affinity["flow_vs_pressure"]
    return {
        "fans": [
            {
                "rdf_equipment": ahu_uri,
                "name": "AHU-1 PackagedVAV Supply Fan",
                "provenance": "EnergyPlus",
                "design": {
                    "design_flow_m3s": flow,
                    "design_pressure_pa": design_p,
                    "design_power_w": design_w,
                },
                "flow_vs_pressure": flow_vs_pressure,
                "flow_vs_power": affinity.get("flow_vs_power", []),
                "system_curve": affinity.get("system_curve", []),
                "vfd_speed_curves": affinity.get("vfd_speed_curves", []),
            }
        ],
        "pumps": [_pump_curve_from_design(model, design_path)],
        "source": "bbartling/alfalfa-energyplus-worker#16",
    }


def _pump_curve_from_design(model: RdfModel, design_path: Path) -> dict[str, Any]:
    doc = json.loads(design_path.read_text(encoding="utf-8"))
    pumps = doc.get("pumps") or []
    if not pumps:
        return _hw_pump_curve_placeholder(
            model,
            design_flow=0.0118,
            design_head_pa=128_000,
            design_power_w=850,
            provenance="EnergyPlus default (autosized placeholder)",
        )
    p0 = pumps[0]
    flow = float((p0.get("design_flow_m3_s") or {}).get("value") or 0.0118)
    head = float((p0.get("design_head_pa") or {}).get("value") or 128_000)
    power = float((p0.get("design_power_w") or {}).get("value") or 850)
    pump_meta = next((p for p in (doc.get("curves") or {}).get("pumps", []) if p.get("pump_id")), None)
    curve_pts = (pump_meta or p0).get("curve_points") or []
    affinity = affinity_pump_curves(flow, head, power)
    flow_vs_head = affinity["flow_vs_head"]
    if curve_pts:
        parsed: list[dict[str, float]] = []
        for pt in curve_pts:
            q = float((pt.get("flow_m3_s") or {}).get("value") or 0.0)
            h = float((pt.get("head_pa") or pt.get("pressure_pa") or {}).get("value") or 0.0)
            if q >= 0 and h > 0:
                parsed.append({"flow_m3s": q, "head_pa": h})
        parsed.sort(key=lambda row: row["flow_m3s"])
        if curve_is_falling_with_flow(parsed, "head_pa"):
            flow_vs_head = parsed
    base = _hw_pump_curve_placeholder(
        model,
        design_flow=flow,
        design_head_pa=head,
        design_power_w=power,
        provenance="EnergyPlus",
    )
    base["flow_vs_head"] = flow_vs_head
    base["system_curve"] = affinity["system_curve"]
    return base


def build_lab_bundle_from_alfalfa(
    run_dir: Path,
    *,
    rdf_path: Path | None = None,
    design_path: Path = DEFAULT_DESIGN,
    fixture_minutes: int = 1440,
    fixture_day: int = 6,
) -> dict[str, Any]:
    model = load_rdf(rdf_path)
    bundle = build_lab_bundle(None, rdf_path=rdf_path)
    design = json.loads(design_path.read_text(encoding="utf-8"))
    ahu1 = next((a for a in design.get("ahus", []) if a.get("id") == "ahu-1"), {})
    bundle["claim"] = "ALFALFA_GENERIC_OFFICE_VAV_PR16"
    bundle["openfdd"] = {"release": "5.0.22", "roles_ref": "bbartling/open-fdd@release/5.0.22"}
    bundle["timeseries"] = extract_timeseries_from_run(
        run_dir, model, minutes=fixture_minutes, day_start=fixture_day, day_end=fixture_day
    )
    bundle["curves"] = build_curves_from_alfalfa(model, design_path)
    bundle["design_values"] = {
        **bundle.get("design_values", {}),
        "alfalfa_design_values": str(design_path),
        "ahu_supply_fan_design_m3s": float((ahu1.get("design_supply_airflow_m3_s") or {}).get("value") or 2.485),
        "cooling_capacity_w": float((ahu1.get("cooling_capacity_w") or {}).get("value") or 0),
        "discharge_air_temp_sp_c": 12.8,
        "static_pressure_reset_enabled": True,
        "economizer_enabled": True,
    }
    perf = design.get("performance") or {}
    bundle["design_values"]["annual_hvac_kwh"] = perf
    bundle["sizing_inventory"]["status"] = "ALFALFA_EPLUS_24_2"
    bundle["zone_modulators"] = dict(DEFAULT_ZONE_MODULATORS)
    return bundle


def write_alfalfa_fixture(
    run_dir: Path,
    dest: Path,
    *,
    rdf_path: Path | None = None,
    fixture_minutes: int = 1440,
    fixture_day: int = 6,
) -> dict[str, Any]:
    bundle = build_lab_bundle_from_alfalfa(
        run_dir, rdf_path=rdf_path, fixture_minutes=fixture_minutes, fixture_day=fixture_day
    )
    write_lab_bundle(bundle, dest)
    return bundle