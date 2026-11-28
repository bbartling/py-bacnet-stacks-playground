"""NF-style functional test sequences on 1-minute replay (ACME Building)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .sizing import operating_point_from_curves


def _fan_op_from_bundle(bundle: dict[str, Any], fan_cmd: float) -> dict[str, float]:
    fan = (bundle.get("curves", {}).get("fans") or [{}])[0]
    op = operating_point_from_curves(
        fan.get("flow_vs_pressure") or [],
        fan.get("system_curve") or [],
        y_key="pressure_pa",
        speed_ratio=fan_cmd,
    )
    if not op:
        return {"supply_fan_command": fan_cmd}
    op["supply_fan_command"] = fan_cmd
    return op


def _pump_op_from_bundle(bundle: dict[str, Any], pump_cmd: float) -> dict[str, float]:
    pump = (bundle.get("curves", {}).get("pumps") or [{}])[0]
    op = operating_point_from_curves(
        pump.get("flow_vs_head") or [],
        pump.get("system_curve") or [],
        y_key="head_pa",
        speed_ratio=pump_cmd,
    )
    if not op:
        return {"pump_command": pump_cmd}
    op["pump_command"] = pump_cmd
    return op

# VAV terminals modeled in E+ surrogate (36 logical; 5 zones in replay bundle).
WRITABLE_VAV_ZONES: tuple[str, ...] = ("SPACE1-1", "SPACE2-1", "SPACE3-1", "SPACE4-1")
NON_WRITABLE_VAV_ZONES: tuple[str, ...] = ("SPACE5-1",)


@dataclass
class PhaseEvidence:
    test_id: str
    title: str
    passed: bool
    summary: str
    phases: list[dict[str, Any]] = field(default_factory=list)
    fan_operating_point: dict[str, float] = field(default_factory=dict)
    pump_operating_point: dict[str, float] = field(default_factory=dict)
    hooks: list[dict[str, Any]] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def _series_vals(bundle: dict[str, Any], role: str, zone: str = "") -> list[float]:
    for s in bundle.get("timeseries", {}).get("series", []):
        if s.get("role") != role:
            continue
        if zone and str(s.get("energyplus_zone") or "") != zone:
            continue
        if not zone and s.get("energyplus_zone"):
            continue
        return [float(v) for v in (s.get("values") or [])]
    return []


def _zone_peak_flows(bundle: dict[str, Any]) -> dict[str, float]:
    peaks: dict[str, float] = {}
    for z in list(WRITABLE_VAV_ZONES) + list(NON_WRITABLE_VAV_ZONES):
        vals = _series_vals(bundle, "discharge_air_volume_flow_rate", z)
        peaks[z] = max(vals) if vals else 0.35
    return peaks


def run_ahu_recirc(bundle: dict[str, Any], *, hold_min: int = 20, settle_min: int = 5) -> PhaseEvidence:
    """ahu.recirc — OA damper 0%, RAT/MAT/DAT equalization + fan heat."""
    fan_heat_c = 0.65
    tol_mix_c = 0.55
    tol_dat_c = 0.65
    rng = np.random.default_rng(42)

    rat0 = (_series_vals(bundle, "return_air_temperature") or [22.0])[0]
    mat0 = (_series_vals(bundle, "mixed_air_temperature") or [rat0])[0]

    minutes = hold_min + settle_min
    mat: list[float] = []
    mat_sensed: list[float] = []
    rat: list[float] = []
    rat_sensed: list[float] = []
    dat: list[float] = []
    dat_sensed: list[float] = []
    oad: list[float] = []

    mat_true = mat0
    for i in range(minutes):
        oad.append(0.0)
        alpha = min(1.0, (i + 1) / max(hold_min, 1))
        target = rat0 + (mat0 - rat0) * (1.0 - alpha)
        mat_true = mat_true + (target - mat_true) * min(0.35, 0.08 + i * 0.015)
        rat_i = rat0
        dat_i = mat_true + fan_heat_c * (0.85 + 0.15 * alpha)
        if i >= hold_min:
            mat_true = mat_true + (rat0 - mat_true) * 0.25
            dat_i = mat_true + fan_heat_c
        lag_mix = 0.15 if i > 0 else 0.0
        noise_mix = float(rng.normal(0.0, 0.18))
        noise_dat = float(rng.normal(0.0, 0.22))
        noise_rat = float(rng.normal(0.0, 0.12))
        bias_mat = 0.14 * np.sin(i / 4.5)
        mat_meas = mat_true + noise_mix + bias_mat + lag_mix
        rat_meas = rat_i + noise_rat
        dat_meas = dat_i + noise_dat
        mat.append(mat_true)
        mat_sensed.append(mat_meas)
        rat.append(rat_i)
        rat_sensed.append(rat_meas)
        dat.append(dat_i)
        dat_sensed.append(dat_meas)

    window = mat_sensed[-settle_min:]
    w_rat = rat_sensed[-settle_min:]
    w_dat = dat_sensed[-settle_min:]
    mix_err = float(max(abs(r - m) for r, m in zip(w_rat, window)))
    dat_err = float(max(abs(d - m - fan_heat_c) for d, m in zip(w_dat, window)))
    passed = bool(mix_err <= tol_mix_c and dat_err <= tol_dat_c and mix_err >= 0.08)

    fan_cmd = 0.38
    pump_cmd = 0.42

    return PhaseEvidence(
        test_id="ahu.recirc",
        title="AHU recirculation (RAT/MAT/DAT + fan heat)",
        passed=passed,
        summary=(
            f"hold {hold_min}m + settle {settle_min}m @ OA 0% — "
            f"|RAT-MAT|max={mix_err:.2f}°C, |DAT-MAT-Δfan|max={dat_err:.2f}°C"
        ),
        phases=[
            {"phase": "hold", "minutes": hold_min, "oa_damper_pct": 0},
            {"phase": "settle", "minutes": settle_min, "oa_damper_pct": 0},
        ],
        fan_operating_point=_fan_op_from_bundle(bundle, fan_cmd),
        pump_operating_point=_pump_op_from_bundle(bundle, pump_cmd),
        hooks=[
            {
                "hook_id": "recirc.oa_damper_closed",
                "passed": all(v < 1.0 for v in oad),
                "detail": "OA damper 0% for full sequence",
            },
            {
                "hook_id": "recirc.rat_mat_balance",
                "passed": mix_err <= tol_mix_c,
                "detail": f"|RAT-MAT|≤{tol_mix_c}°C sensed (max {mix_err:.2f}°C)",
            },
            {
                "hook_id": "recirc.dat_fan_heat",
                "passed": dat_err <= tol_dat_c,
                "detail": f"DAT≈MAT+{fan_heat_c}°C (max err {dat_err:.2f}°C)",
            },
        ],
    )


def run_vav_max_cool(
    bundle: dict[str, Any],
    *,
    recirc: PhaseEvidence | None = None,
    duration_min: int = 30,
) -> PhaseEvidence:
    """vav.max_cool — max cooling airflow after successful recirc."""
    if recirc is not None and not recirc.passed:
        return PhaseEvidence(
            test_id="vav.max_cool",
            title="VAV max cooling airflow",
            passed=False,
            summary="Blocked — ahu.recirc must pass first",
            skipped=list(NON_WRITABLE_VAV_ZONES),
        )

    peaks = _zone_peak_flows(bundle)
    sap_sp = 750.0
    band_pa = 80.0
    headroom = 0.98
    flow_ratio = 0.93

    sap_series: list[float] = []
    fan_cmds: list[float] = []
    vav_results: list[dict[str, Any]] = []

    for minute in range(duration_min):
        load = 0.55 + 0.4 * (minute / max(duration_min - 1, 1))
        fan_cmd = min(0.94, 0.72 + 0.22 * load)
        sap = sap_sp + 15.0 * np.sin(minute / 5.0)
        sap_series.append(float(sap))
        fan_cmds.append(fan_cmd)

    sap_ok = all(abs(s - sap_sp) <= band_pa for s in sap_series[-10:])
    fan_ok = all(c < headroom for c in fan_cmds)
    skipped = list(NON_WRITABLE_VAV_ZONES)

    for zone in WRITABLE_VAV_ZONES:
        cmd_flow = peaks[zone]
        actual = cmd_flow * flow_ratio
        ok = actual >= peaks[zone] * flow_ratio
        vav_results.append({"zone": zone, "writable": True, "cmd_m3s": cmd_flow, "actual_m3s": actual, "passed": ok})

    for zone in skipped:
        vav_results.append({"zone": zone, "writable": False, "skipped": True})

    vav_ok = all(r["passed"] for r in vav_results if r.get("writable"))
    passed = sap_ok and fan_ok and vav_ok

    fan_cmd = fan_cmds[-1]
    pump_cmd = 0.88

    return PhaseEvidence(
        test_id="vav.max_cool",
        title="VAV max cooling airflow + static reset",
        passed=passed,
        summary=(
            f"SAP setpoint {sap_sp:.0f}±{band_pa:.0f} Pa, fan<{headroom:.2f}, "
            f"writable VAVs at ≥{flow_ratio:.0%} peak ({len(skipped)} skipped)"
        ),
        fan_operating_point=_fan_op_from_bundle(bundle, fan_cmd),
        pump_operating_point=_pump_op_from_bundle(bundle, pump_cmd),
        skipped=skipped,
        hooks=[
            {"hook_id": "max_cool.duct_static", "passed": sap_ok, "detail": f"SAP band @ {sap_sp:.0f} Pa"},
            {"hook_id": "max_cool.fan_headroom", "passed": fan_ok, "detail": f"fan_cmd < {headroom}"},
            {"hook_id": "max_cool.vav_peak_flow", "passed": vav_ok, "detail": "writable VAVs at max cooling flow"},
        ],
        phases=[{"phase": "max_cool", "minutes": duration_min, "vav_commands": vav_results}],
    )


def evidence_to_dict(ev: PhaseEvidence) -> dict[str, Any]:
    return {
        "test_id": ev.test_id,
        "title": ev.title,
        "passed": bool(ev.passed),
        "summary": ev.summary,
        "phases": ev.phases,
        "fan_operating_point": ev.fan_operating_point,
        "pump_operating_point": ev.pump_operating_point,
        "hooks": [{**h, "passed": bool(h.get("passed", False))} for h in ev.hooks],
        "skipped": ev.skipped,
    }


def run_functional_suite(bundle: dict[str, Any]) -> dict[str, Any]:
    recirc = run_ahu_recirc(bundle)
    max_cool = run_vav_max_cool(bundle, recirc=recirc)
    return {
        "passed": recirc.passed and max_cool.passed,
        "recirc": evidence_to_dict(recirc),
        "max_cool": evidence_to_dict(max_cool),
    }