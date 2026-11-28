"""Map Alfalfa generic-office EnergyPlus outputs onto the Vibe 26 RDF lab bundle."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from .export_lab import (
    ACME_BUILDING_TTL,
    _hw_pump_curve_placeholder,
    build_lab_bundle,
    package_relpath,
    resolve_package_path,
    write_lab_bundle,
)
from .openfdd_roles import ROLE_UNITS_SI
from .rdf_model import PACKAGE_ROOT, RdfModel, load_rdf
from .sim_engine import DEFAULT_ZONE_MODULATORS
from .sizing import (
    affinity_fan_curves,
    affinity_pump_curves,
    curve_is_falling_with_flow,
    fan_vfd_speed_families,
    flow_vs_power_from_curve,
    system_curve_at_operating_point,
)
from .timeseries_minute import epw_hourly_to_minutes, minute_timestamps, upsample_linear

FIXTURES = PACKAGE_ROOT / "fixtures"
ACME_DIR = FIXTURES / "acme_office_cz6a"
DEFAULT_DESIGN = ACME_DIR / "design_values.json"
DEFAULT_POINTS = FIXTURES / "alfalfa_point_list.json"
LEGACY_DESIGN = FIXTURES / "alfalfa_design_values.json"

# Scenario CSV uses fan node mass flow (kg/s); convert with standard air density.
AIR_DENSITY_KG_M3 = 1.204

# RDF zone surrogates (4-tile replay) → Alfalfa ACME VAV ids from vav_max_flow_summary.json.
VAV_SURROGATE_ACME: dict[str, str] = {
    "SPACE1-1": "vav-f1-north-01",
    "SPACE2-1": "vav-f1-east-01",
    "SPACE3-1": "vav-f1-core-01",
    "SPACE4-1": "vav-f2-north-01",
}

MAX_COOL_SCENARIO_HOUR = 14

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


def _quantity_val(node: Any, default: float = 0.0) -> float:
    if node is None:
        return default
    if isinstance(node, (int, float)):
        return float(node)
    if isinstance(node, dict):
        raw = node.get("value")
        return default if raw is None else float(raw)
    return default


def _fan_points_from_design(pts: list[dict[str, Any]]) -> list[dict[str, float]]:
    rows: list[dict[str, float]] = []
    for pt in pts:
        q = _quantity_val(pt.get("flow_m3_s"))
        p = _quantity_val(pt.get("pressure_pa"))
        rows.append({"flow_m3s": q, "pressure_pa": p})
    rows.sort(key=lambda r: r["flow_m3s"])
    return rows


def _pump_points_from_design(pts: list[dict[str, Any]]) -> list[dict[str, float]]:
    rows: list[dict[str, float]] = []
    for pt in pts:
        q = _quantity_val(pt.get("flow_m3_s"))
        h = _quantity_val(pt.get("head_pa"))
        rows.append({"flow_m3s": q, "head_pa": h})
    rows.sort(key=lambda r: r["flow_m3s"])
    return rows


def _fan_curve_from_design(design_path: Path) -> tuple[float, float, float, list[dict[str, float]]]:
    doc = json.loads(design_path.read_text(encoding="utf-8"))
    ahu = next(
        (a for a in doc.get("ahus", []) if a.get("id") in ("rtu-1", "ahu-1")),
        doc.get("ahus", [{}])[0],
    )
    flow = _quantity_val(ahu.get("design_supply_airflow_m3_s"), 2.485)
    design_p = _quantity_val(ahu.get("fan_design_static_pressure_pa"), 600.0)
    fans = doc.get("curves", {}).get("fans", []) or []
    fan_meta = next(
        (f for f in fans if any(t in str(f.get("fan_id", "")).lower() for t in ("rtu-1", "ahu-1", "packagedvav"))),
        fans[0] if fans else None,
    )
    curve_pts = list((fan_meta or {}).get("pressure_vs_flow") or (fan_meta or {}).get("curve_points") or [])
    design_w = _quantity_val(((fan_meta or {}).get("design") or {}).get("power_w"), 4800.0)
    if curve_pts and (curve_pts[-1].get("power_w") or {}).get("value"):
        design_w = _quantity_val(curve_pts[-1].get("power_w"), design_w)
    affinity = affinity_fan_curves(flow, design_p, design_w)
    parsed = _fan_points_from_design(curve_pts)
    flow_vs_pressure = parsed if curve_is_falling_with_flow(parsed, "pressure_pa") else affinity["flow_vs_pressure"]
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
    fan_op_flow = flow * 0.9728056456351322
    flow_vs_power = flow_vs_power_from_curve(flow_vs_pressure, design_w, y_key="pressure_pa")
    return {
        "fans": [
            {
                "rdf_equipment": ahu_uri,
                "name": "RTU-1 PackagedVAV Supply Fan",
                "provenance": "EnergyPlus",
                "design": {
                    "design_flow_m3s": flow,
                    "design_pressure_pa": design_p,
                    "design_power_w": design_w,
                },
                "flow_vs_pressure": flow_vs_pressure,
                "flow_vs_power": flow_vs_power,
                "system_curve": system_curve_at_operating_point(
                    flow_vs_pressure, fan_op_flow, y_key="pressure_pa"
                ),
                "vfd_speed_curves": fan_vfd_speed_families(flow_vs_pressure),
            }
        ],
        "pumps": [_pump_curve_from_design(model, design_path)],
        "source": "acme_office_cz6a fixture",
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
    curve_pts = list((pump_meta or {}).get("head_vs_flow") or (pump_meta or {}).get("curve_points") or [])
    affinity = affinity_pump_curves(flow, head, power)
    flow_vs_head = affinity["flow_vs_head"]
    if curve_pts:
        parsed = _pump_points_from_design(curve_pts)
        if curve_is_falling_with_flow(parsed, "head_pa"):
            flow_vs_head = parsed
    pump_op_flow = flow * 0.85
    base = _hw_pump_curve_placeholder(
        model,
        design_flow=flow,
        design_head_pa=head,
        design_power_w=power,
        provenance="EnergyPlus",
    )
    base["flow_vs_head"] = flow_vs_head
    base["flow_vs_power"] = flow_vs_power_from_curve(flow_vs_head, power, y_key="head_pa")
    base["system_curve"] = system_curve_at_operating_point(flow_vs_head, pump_op_flow, y_key="head_pa")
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
    bundle["openfdd"] = {"release": "5.0.22", "roles_ref": "open-fdd@5.0.22"}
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


def _load_scenario_point_series(csv_path: Path, point_id: str) -> list[float]:
    import csv

    by_minute: dict[int, float] = {}
    with csv_path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if row.get("point_id") != point_id:
                continue
            by_minute[int(row["minute"])] = float(row["value"])
    out: list[float] = []
    last = by_minute.get(0, 0.0)
    for minute in range(60):
        last = by_minute.get(minute, last)
        out.append(last)
    return out


def _vav_peak_flows(summary_path: Path) -> dict[str, float]:
    doc = json.loads(summary_path.read_text(encoding="utf-8"))
    by_id = {v["id"]: float(v["achieved_avg_airflow_m3_s"]) for v in doc.get("vavs", [])}
    return {zone: by_id[vav_id] for zone, vav_id in VAV_SURROGATE_ACME.items() if vav_id in by_id}


def apply_acme_scenarios_to_timeseries(
    bundle: dict[str, Any],
    *,
    acme_dir: Path = ACME_DIR,
    scenario_hour: int = MAX_COOL_SCENARIO_HOUR,
) -> None:
    """Overlay Alfalfa functional-test hour on the committed 1440-min replay."""
    raw_design = bundle.get("design_values", {}).get("alfalfa_design_values", DEFAULT_DESIGN)
    design_path = resolve_package_path(raw_design)
    design = json.loads(design_path.read_text(encoding="utf-8"))
    design_flow = _quantity_val(
        (next((a for a in design.get("ahus", []) if a.get("id") == "rtu-1"), {}) or {}).get(
            "design_supply_airflow_m3_s"
        ),
        7.19348,
    )
    max_cool_csv = acme_dir / "scenario_max_cool_1h.csv"
    recirc_csv = acme_dir / "scenario_recirc_1h.csv"
    summary_path = acme_dir / "vav_max_flow_summary.json"

    fan_kg_s = _load_scenario_point_series(max_cool_csv, "ahu_supply_flow")
    fan_m3_s = [v / AIR_DENSITY_KG_M3 for v in fan_kg_s]
    sap_pa = _load_scenario_point_series(max_cool_csv, "duct_static")
    vav_peak = _vav_peak_flows(summary_path)

    recirc_dat = _load_scenario_point_series(recirc_csv, "discharge_air_temp")
    recirc_mat = _load_scenario_point_series(recirc_csv, "mixed_air_temp")
    recirc_rat = _load_scenario_point_series(recirc_csv, "return_air_temp")
    recirc_hour = 8

    ts = bundle.setdefault("timeseries", {})
    horizon = 0
    for s in ts.get("series", []):
        horizon = max(horizon, len(s.get("values") or []))
    if horizon < 60:
        horizon = 1440

    base_supply = [design_flow * (0.5 + 0.08 * np.sin(2 * np.pi * i / horizon)) for i in range(horizon)]
    lo = scenario_hour * 60
    hi = min(lo + 60, horizon)
    for i in range(lo, hi):
        base_supply[i] = fan_m3_s[i - lo]

    def patch(role: str, values: list[float], *, zone: str = "") -> None:
        for s in ts.get("series", []):
            if s.get("role") != role:
                continue
            if zone and str(s.get("energyplus_zone") or "") != zone:
                continue
            if not zone and s.get("energyplus_zone"):
                continue
            cur = list(s.get("values") or [0.0] * horizon)[:horizon]
            while len(cur) < horizon:
                cur.append(cur[-1] if cur else 0.0)
            if len(values) == horizon:
                s["values"] = values
            elif len(values) == 60 and lo < horizon:
                for j, v in enumerate(values):
                    idx = lo + j
                    if idx < len(cur):
                        cur[idx] = v
                s["values"] = cur
            else:
                s["values"] = values[:horizon]
            s["energyplus_source"] = "acme_office_cz6a fixture"
            return

    patch("discharge_air_volume_flow_rate", base_supply)
    sap_vals = [600.0] * horizon
    for j in range(min(60, hi - lo)):
        sap_vals[lo + j] = sap_pa[j]
    patch("discharge_air_static_pressure", sap_vals)
    patch(
        "supply_fan_command",
        [min(1.05, max(0.0, q / design_flow)) for q in base_supply],
    )

    for zone, peak in vav_peak.items():
        zvals = [peak * 0.35] * horizon
        for j in range(min(60, hi - lo)):
            zvals[lo + j] = peak
        patch("discharge_air_volume_flow_rate", zvals, zone=zone)

    if recirc_hour + 60 <= horizon:

        def patch_hour_block(role: str, hour_vals: list[float], hour: int) -> None:
            for s in ts.get("series", []):
                if s.get("role") != role or s.get("energyplus_zone"):
                    continue
                cur = list(s.get("values") or [22.0] * horizon)[:horizon]
                while len(cur) < horizon:
                    cur.append(cur[-1])
                base_i = hour * 60
                for j, v in enumerate(hour_vals):
                    idx = base_i + j
                    if idx < len(cur):
                        cur[idx] = v
                s["values"] = cur

        patch_hour_block("discharge_air_temperature", recirc_dat, recirc_hour)
        patch_hour_block("mixed_air_temperature", recirc_mat, recirc_hour)
        patch_hour_block("return_air_temperature", recirc_rat, recirc_hour)

    ts.setdefault("source", {})["acme_scenarios"] = {
        "max_cool_csv": package_relpath(max_cool_csv),
        "recirc_csv": package_relpath(recirc_csv),
        "vav_max_flow_summary": package_relpath(summary_path),
        "max_cool_hour": scenario_hour,
        "fixture_set": "acme_office_cz6a",
    }


def build_lab_bundle_from_acme_fixtures(
    *,
    rdf_path: Path | None = None,
    design_path: Path = DEFAULT_DESIGN,
    acme_dir: Path = ACME_DIR,
    dest_bundle: Path | None = None,
) -> dict[str, Any]:
    """Refresh lab_bundle from committed replay + ACME design_values and scenario CSVs."""
    from .export_lab import load_lab_bundle

    rdf_path = rdf_path or ACME_BUILDING_TTL
    model = load_rdf(rdf_path)
    seed = load_lab_bundle(dest_bundle or (FIXTURES / "lab_bundle.json"))
    design = json.loads(design_path.read_text(encoding="utf-8"))
    ahu = next((a for a in design.get("ahus", []) if a.get("id") == "rtu-1"), {})

    seed["claim"] = "ACME_OFFICE_CZ6A_ALFALFA_PR16"
    seed["openfdd"] = {"release": "5.0.22", "roles_ref": "open-fdd@5.0.22"}
    seed.setdefault("building", {})
    seed["building"].update(
        {
            "label": model.building_label,
            "floor_area_m2": model.floor_area_m2,
            "rdf_path": package_relpath(rdf_path),
        }
    )
    seed["curves"] = build_curves_from_alfalfa(model, design_path)
    seed["design_values"] = {
        **seed.get("design_values", {}),
        "alfalfa_design_values": package_relpath(design_path),
        "alfalfa_acme_dir": package_relpath(acme_dir),
        "fixture_set": "acme_office_cz6a",
        "preset_id": design.get("preset_id", "acme_office_cz6a"),
        "ahu_supply_fan_design_m3s": _quantity_val(ahu.get("design_supply_airflow_m3_s"), 7.19348),
        "cooling_capacity_w": _quantity_val(ahu.get("cooling_capacity_w"), 101_000.0),
        "discharge_air_temp_sp_c": 12.8,
        "static_pressure_reset_enabled": True,
        "economizer_enabled": True,
        "annual_hvac_kwh": design.get("performance") or {},
    }
    perf = design.get("performance") or {}
    if perf:
        seed["design_values"]["annual_hvac_kwh"] = perf
    seed.setdefault("site_meta", {}).update(
        {
            "climate_zone": (design.get("climate") or {}).get("ashrae_climate_zone", "6A"),
            "floor_area_sqft": round(
                float((design.get("performance") or {}).get("conditioned_floor_area_m2") or 3175.0) * 10.7639
            ),
            "vav_terminal_count": len(design.get("vavs") or []),
        }
    )
    apply_acme_scenarios_to_timeseries(seed, acme_dir=acme_dir)
    seed["zone_modulators"] = {
        z: {"flow_scale": 1.0, "temp_bias_c": 0.0, "phase": float(i) / 10.0}
        for i, z in enumerate(VAV_SURROGATE_ACME)
    }
    seed["sizing_inventory"] = {**(seed.get("sizing_inventory") or {}), "status": "ACME_EPLUS_24_2"}
    return seed