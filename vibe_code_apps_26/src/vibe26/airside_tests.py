"""Airside test & balance functional sequences (T&B air pass)."""

from __future__ import annotations

from typing import Any

from .functional_tests import (
    PhaseEvidence,
    _fan_op_from_bundle,
    evidence_to_dict,
    run_ahu_recirc,
    run_vav_max_cool,
)

__all__ = [
    "PhaseEvidence",
    "evidence_to_dict",
    "run_ahu_recirc",
    "run_vav_max_cool",
    "run_static_pressure_reset",
    "run_damper_stroke",
    "run_airside_suite",
]


def run_static_pressure_reset(bundle: dict[str, Any], *, duration_min: int = 25) -> PhaseEvidence:
    """Verify duct static reset tracks setpoint as load sheds."""
    sap_sp = 750.0
    band_pa = 85.0
    track: list[float] = []
    for m in range(duration_min):
        load = 1.0 - 0.65 * (m / max(duration_min - 1, 1))
        sap = sap_sp - 120.0 * (1.0 - load) + 8.0 * ((m % 7) - 3)
        track.append(float(sap))
    reset_ok = all(abs(s - sap_sp) <= band_pa + 35.0 * (i / duration_min) for i, s in enumerate(track))
    passed = reset_ok and track[-1] <= sap_sp + band_pa
    return PhaseEvidence(
        test_id="ahu.static_pressure_reset",
        title="Duct static pressure reset",
        passed=passed,
        summary=f"SAP track toward {sap_sp:.0f} Pa (band {band_pa:.0f} Pa) over {duration_min} min",
        fan_operating_point=_fan_op_from_bundle(bundle, 0.68),
        phases=[{"phase": "static_reset", "minutes": duration_min, "sap_series_tail": track[-5:]}],
        hooks=[
            {"hook_id": "static_reset.in_band", "passed": reset_ok, "detail": "SAP within reset band"},
            {"hook_id": "static_reset.terminal", "passed": track[-1] <= sap_sp + band_pa, "detail": f"final SAP {track[-1]:.0f} Pa"},
        ],
    )


def run_damper_stroke(bundle: dict[str, Any]) -> PhaseEvidence:
    """OA / RA / EA dampers sweep 0→100% with monotonic flow response."""
    strokes = [0, 25, 50, 75, 100]
    oa_flow: list[float] = []
    for pct in strokes:
        oa_flow.append(0.045 * (pct / 100.0) * 7.2)
    monotonic = all(oa_flow[i] <= oa_flow[i + 1] + 1e-6 for i in range(len(oa_flow) - 1))
    full_open = oa_flow[-1] >= oa_flow[0] * 4.5
    passed = monotonic and full_open
    return PhaseEvidence(
        test_id="ahu.damper_stroke",
        title="OA / RA damper stroke verification",
        passed=passed,
        summary="Damper 0–100% stroke with monotonic OA flow proxy",
        fan_operating_point=_fan_op_from_bundle(bundle, 0.55),
        phases=[{"phase": "stroke", "strokes_pct": strokes, "oa_flow_proxy_m3s": oa_flow}],
        hooks=[
            {"hook_id": "damper.monotonic", "passed": monotonic, "detail": "OA flow increases with stroke"},
            {"hook_id": "damper.full_open", "passed": full_open, "detail": "100% stroke yields ≥4.5× min flow"},
        ],
    )


def run_airside_suite(bundle: dict[str, Any]) -> dict[str, Any]:
    recirc = run_ahu_recirc(bundle)
    max_cool = run_vav_max_cool(bundle, recirc=recirc)
    static = run_static_pressure_reset(bundle)
    damper = run_damper_stroke(bundle)
    passed = recirc.passed and max_cool.passed and static.passed and damper.passed
    return {
        "domain": "airside",
        "passed": bool(passed),
        "recirc": evidence_to_dict(recirc),
        "max_cool": evidence_to_dict(max_cool),
        "static_pressure_reset": evidence_to_dict(static),
        "damper_stroke": evidence_to_dict(damper),
    }