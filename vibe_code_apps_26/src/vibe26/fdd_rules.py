"""Example functional-test / FDD rules for the lab replay."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class RuleResult:
    rule_id: str
    title: str
    passed: bool
    summary: str
    details: dict[str, Any]


def _series_by_role(bundle: dict[str, Any], role: str) -> list[float]:
    for s in bundle.get("timeseries", {}).get("series", []):
        if s.get("role") == role:
            return list(s.get("values") or [])
    return []


def _series_by_role_prefix(bundle: dict[str, Any], prefix: str) -> list[list[float]]:
    out: list[list[float]] = []
    for s in bundle.get("timeseries", {}).get("series", []):
        if str(s.get("role", "")).startswith(prefix):
            out.append(list(s.get("values") or []))
    return out


def rule_ahu_dat_deviation(bundle: dict[str, Any], *, tol_c: float = 2.0) -> RuleResult:
    dat = _series_by_role(bundle, "discharge_air_temperature")
    sp = _series_by_role(bundle, "discharge_air_temperature_setpoint")
    if not dat or not sp:
        return RuleResult("FDD-AHU-DAT", "AHU DAT tracking", False, "Missing DAT series", {})
    sp_val = sp[0]
    max_dev = max(abs(x - sp_val) for x in dat)
    passed = max_dev <= tol_c
    return RuleResult(
        "FDD-AHU-DAT",
        "AHU discharge air temperature deviation",
        passed,
        f"Max |DAT - SP| = {max_dev:.2f} °C (limit {tol_c} °C)",
        {"max_deviation_c": max_dev, "setpoint_c": sp_val},
    )


def rule_static_pressure_tracking(bundle: dict[str, Any], *, band_pa: float = 200.0) -> RuleResult:
    sap = _series_by_role(bundle, "discharge_air_static_pressure")
    if not sap:
        return RuleResult("FDD-AHU-SAP", "Static pressure tracking", False, "Missing static pressure series", {})
    p95 = sorted(sap)[int(0.95 * (len(sap) - 1))]
    p05 = sorted(sap)[int(0.05 * (len(sap) - 1))]
    span = p95 - p05
    passed = span <= band_pa
    return RuleResult(
        "FDD-AHU-SAP",
        "Supply air static pressure reset band",
        passed,
        f"5–95% span = {span:.0f} Pa (limit {band_pa:.0f} Pa)",
        {"p05_pa": p05, "p95_pa": p95, "span_pa": span},
    )


def rule_vav_airflow_tracking(bundle: dict[str, Any], *, min_ratio: float = 0.15) -> RuleResult:
    flows = _series_by_role_prefix(bundle, "vav")
    flows = [
        s
        for s in bundle.get("timeseries", {}).get("series", [])
        if s.get("role") == "discharge_air_volume_flow_rate" and s.get("energyplus_zone")
    ]
    if not flows:
        return RuleResult("FDD-VAV-FLOW", "VAV airflow tracking", False, "Missing VAV flow series", {})
    worst = 0.0
    for s in flows:
        vals = [float(v) for v in s.get("values") or [] if v is not None]
        if not vals:
            continue
        design = max(vals)
        worst = max(worst, min(vals) / design if design > 0 else 0.0)
    passed = worst >= min_ratio
    return RuleResult(
        "FDD-VAV-FLOW",
        "VAV minimum flow ratio",
        passed,
        f"Minimum flow / peak = {worst:.2f} (limit {min_ratio:.2f})",
        {"min_to_peak_ratio": worst},
    )


def rule_simultaneous_heat_cool(bundle: dict[str, Any], *, kw_threshold: float = 50.0) -> RuleResult:
    # Fixture: infer from reheat valve + DAT below setpoint while cooling coils active (proxy)
    reheat = [
        s
        for s in bundle.get("timeseries", {}).get("series", [])
        if s.get("role") == "terminal_unit_heating_valve_position_command"
    ]
    reheat_vals = list(reheat[0].get("values") or []) if reheat else []
    dat = _series_by_role(bundle, "discharge_air_temperature")
    sp = _series_by_role(bundle, "discharge_air_temperature_setpoint")
    if not reheat_vals or not dat:
        return RuleResult("FDD-SIM-HC", "Simultaneous heat/cool", True, "No reheat signal — skipped", {"skipped": True})
    violations = sum(1 for i, rh in enumerate(reheat_vals) if rh > 25 and dat[i] < (sp[0] - 0.5))
    passed = violations == 0
    return RuleResult(
        "FDD-SIM-HC",
        "Simultaneous heat and cool (proxy)",
        passed,
        f"{violations} timesteps with reheat + cold SAT",
        {"violation_timesteps": violations},
    )


def rule_zone_temp_band(bundle: dict[str, Any], *, lo: float = 21.1, hi: float = 23.9) -> RuleResult:
    zones = [s for s in bundle.get("timeseries", {}).get("series", []) if s.get("role") == "zone_air_temperature"]
    if not zones:
        return RuleResult("FDD-ZONE-T", "Zone temperature band", False, "Missing zone temperature series", {})
    oob = 0
    total = 0
    for s in zones:
        for v in s.get("values") or []:
            total += 1
            if v < lo or v > hi:
                oob += 1
    frac = oob / total if total else 0.0
    passed = frac <= 0.05
    return RuleResult(
        "FDD-ZONE-T",
        "Zone air temperature 21.1–23.9 °C",
        passed,
        f"{oob}/{total} samples outside band ({frac:.1%})",
        {"out_of_band_fraction": frac, "lo_c": lo, "hi_c": hi},
    )


RULES: list[tuple[str, Callable[[dict[str, Any]], RuleResult]]] = [
    ("ahu_dat", rule_ahu_dat_deviation),
    ("ahu_static", rule_static_pressure_tracking),
    ("vav_flow", rule_vav_airflow_tracking),
    ("sim_hc", rule_simultaneous_heat_cool),
    ("zone_temp", rule_zone_temp_band),
]


def run_all_rules(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "rule_id": r.rule_id,
            "title": r.title,
            "passed": r.passed,
            "summary": r.summary,
            "details": r.details,
        }
        for _name, fn in RULES
        for r in [fn(bundle)]
    ]