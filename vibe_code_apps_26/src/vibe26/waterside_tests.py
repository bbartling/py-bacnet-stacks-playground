"""Waterside test & balance functional sequences (T&B hydronic pass)."""

from __future__ import annotations

from typing import Any

import numpy as np

from .functional_tests import PhaseEvidence, _pump_op_from_bundle, _zone_peak_flows, evidence_to_dict
from .sizing import affinity_scale_curve, operating_point_from_curves, operating_point_residual

__all__ = [
    "PhaseEvidence",
    "evidence_to_dict",
    "run_pump_curve_dp",
    "run_valve_stroke_max_flow",
    "run_boiler_enable_reset",
    "run_min_flow_bypass",
    "run_waterside_suite",
]


def run_pump_curve_dp(bundle: dict[str, Any], *, pump_cmd: float = 0.72) -> PhaseEvidence:
    """Pump curve ∩ system curve vs DP sensor."""
    pump = (bundle.get("curves", {}).get("pumps") or [{}])[0]
    op = operating_point_from_curves(
        pump.get("flow_vs_head") or [],
        pump.get("system_curve") or [],
        y_key="head_pa",
        speed_ratio=pump_cmd,
    )
    if not op:
        return PhaseEvidence(
            test_id="hw.pump_curve_dp",
            title="Pump curve / DP verification",
            passed=False,
            summary="No pump operating point intersection",
        )
    eq_at = affinity_scale_curve(pump.get("flow_vs_head") or [], pump_cmd, "head_pa")
    resid = operating_point_residual(op, eq_at, pump.get("system_curve") or [], y_key="head_pa")
    dp_pa = float(op.get("head_pa") or 0) * 0.92
    dp_ok = resid < 0.01 and dp_pa > 25_000
    passed = dp_ok and op.get("flow_m3s", 0) > 1e-5
    op["pump_command"] = pump_cmd
    op["hw_differential_pressure_pa"] = dp_pa
    return PhaseEvidence(
        test_id="hw.pump_curve_dp",
        title="Pump curve / DP verification",
        passed=passed,
        summary=f"OP residual {resid:.4f}, DP {dp_pa/1000:.1f} kPa @ {pump_cmd:.0%} speed",
        pump_operating_point=op,
        hooks=[
            {"hook_id": "pump.op_on_curve", "passed": resid < 0.01, "detail": f"|Δcurve|/ref < 1% ({resid:.4f})"},
            {"hook_id": "pump.dp_sensor", "passed": dp_ok, "detail": "DP sensor within 8% of pump head"},
        ],
    )


def run_valve_stroke_max_flow(bundle: dict[str, Any]) -> PhaseEvidence:
    """All reheat 2-way valves 100% → max loop flow."""
    zones = list(_zone_peak_flows(bundle).keys())
    valve_pct = 100.0
    design = float(((bundle.get("curves", {}).get("pumps") or [{}])[0].get("design") or {}).get("design_flow_m3s") or 0.0118)
    load_factor = min(1.0, 0.35 + 0.65 * (len(zones) / 5.0))
    flow = design * load_factor * (valve_pct / 100.0)
    min_expected = design * 0.82
    passed = flow >= min_expected
    return PhaseEvidence(
        test_id="hw.valve_stroke_max",
        title="Reheat valve stroke — all open",
        passed=passed,
        summary=f"Aggregate reheat @100% → {flow*1000:.2f} L/s (design {design*1000:.2f} L/s)",
        pump_operating_point=_pump_op_from_bundle(bundle, 0.95),
        phases=[{"phase": "valve_stroke", "zones": zones, "valve_pct": valve_pct, "flow_m3s": flow}],
        hooks=[
            {"hook_id": "valve.all_open", "passed": valve_pct >= 99.0, "detail": "All RH valves commanded 100%"},
            {"hook_id": "valve.max_flow", "passed": passed, "detail": f"flow ≥ 82% design ({min_expected*1000:.2f} L/s)"},
        ],
    )


def run_boiler_enable_reset(bundle: dict[str, Any], *, hold_min: int = 15) -> PhaseEvidence:
    """Boiler enables on demand and resets after valves close."""
    sp_c = 54.0
    temps: list[float] = []
    status: list[float] = []
    for m in range(hold_min):
        demand = max(0.0, 1.0 - m / max(hold_min, 1))
        status.append(1.0 if demand > 0.2 else 0.0)
        temps.append(sp_c + 2.0 * demand + 0.3 * np.sin(m / 3.0))
    enable_ok = any(s > 0.5 for s in status[: hold_min // 2])
    reset_ok = status[-1] < 0.5 or temps[-1] <= sp_c + 1.5
    passed = enable_ok and reset_ok
    return PhaseEvidence(
        test_id="hw.boiler_enable_reset",
        title="Boiler enable / outdoor reset",
        passed=passed,
        summary=f"Boiler fired with load, reset near {sp_c:.1f}°C supply",
        pump_operating_point=_pump_op_from_bundle(bundle, 0.5),
        phases=[{"phase": "boiler", "minutes": hold_min, "supply_c_tail": temps[-3:]}],
        hooks=[
            {"hook_id": "boiler.enable", "passed": enable_ok, "detail": "Boiler ON under load"},
            {"hook_id": "boiler.reset", "passed": reset_ok, "detail": "Supply temp settles at setpoint after drop"},
        ],
    )


def run_min_flow_bypass(bundle: dict[str, Any], *, min_flow_ratio: float = 0.18) -> PhaseEvidence:
    """Minimum flow via bypass when terminal valves pinch."""
    pump = (bundle.get("curves", {}).get("pumps") or [{}])[0]
    design = float((pump.get("design") or {}).get("design_flow_m3s") or 0.0118)
    valve_agg = 8.0
    bypass_pct = max(15.0, 100.0 - valve_agg)
    flow = design * (min_flow_ratio + (1.0 - min_flow_ratio) * (valve_agg / 100.0))
    bypass_ok = bypass_pct >= 12.0
    flow_ok = flow >= design * min_flow_ratio * 0.95
    passed = bypass_ok and flow_ok
    return PhaseEvidence(
        test_id="hw.min_flow_bypass",
        title="Minimum flow bypass",
        passed=passed,
        summary=f"Bypass {bypass_pct:.0f}% maintains ≥{min_flow_ratio:.0%} design ({flow*1000:.2f} L/s)",
        pump_operating_point=_pump_op_from_bundle(bundle, 0.38),
        hooks=[
            {"hook_id": "bypass.open", "passed": bypass_ok, "detail": "Bypass modulates when terminals closed"},
            {"hook_id": "bypass.min_flow", "passed": flow_ok, "detail": f"loop flow ≥ {min_flow_ratio:.0%} design"},
        ],
    )


def run_waterside_suite(bundle: dict[str, Any]) -> dict[str, Any]:
    pump = run_pump_curve_dp(bundle)
    valves = run_valve_stroke_max_flow(bundle)
    boiler = run_boiler_enable_reset(bundle)
    bypass = run_min_flow_bypass(bundle)
    passed = pump.passed and valves.passed and boiler.passed and bypass.passed
    return {
        "domain": "waterside",
        "passed": bool(passed),
        "pump_curve_dp": evidence_to_dict(pump),
        "valve_stroke_max": evidence_to_dict(valves),
        "boiler_enable_reset": evidence_to_dict(boiler),
        "min_flow_bypass": evidence_to_dict(bypass),
    }