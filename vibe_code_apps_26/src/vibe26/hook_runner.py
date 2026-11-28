"""Server-side hook contract for Hook validation (mirrors browser harness)."""

from __future__ import annotations

from typing import Any

# Example hook specs: Haystack/223P roles → assert predicate
BUILTIN_HOOKS: list[dict[str, Any]] = [
    {
        "id": "hook_economizer_enable",
        "title": "Economizer enable when OA cool",
        "reads": ["outdoor_air_temp", "mixed_air_temp", "ahu_outdoor_air_flow"],
        "expect": "oa_flow_positive_when_oat_below_return",
    },
    {
        "id": "hook_dat_reset",
        "title": "DAT tracks cooling setpoint",
        "reads": ["ahu_discharge_air_temp", "ahu_discharge_air_temp_sp"],
        "expect": "dat_within_2C",
    },
    {
        "id": "hook_static_pressure",
        "title": "Static pressure within control band",
        "reads": ["ahu_static_pressure"],
        "expect": "sap_between_400_1200",
    },
    {
        "id": "hook_vav_min_flow",
        "title": "VAV airflow above minimum",
        "reads": ["vav_discharge_air_flow"],
        "expect": "vav_min_ratio",
    },
]


def evaluate_builtin_hooks(points: dict[str, float]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    oa = points.get("outdoor_air_temp") or points.get("mixed_air_temp", 10)
    ra = points.get("return_air_temp") or 22.0
    dat = points.get("ahu_discharge_air_temp") or 13.0
    sp = points.get("ahu_discharge_air_temp_sp") or 12.8
    sap = points.get("ahu_static_pressure") or 800.0
    vav = points.get("vav_discharge_air_flow") or 0.3

    for hook in BUILTIN_HOOKS:
        passed = False
        detail = ""
        exp = hook["expect"]
        if exp == "oa_flow_positive_when_oat_below_return":
            passed = (points.get("ahu_outdoor_air_flow") or 0) > 0.15 if oa < ra else True
            detail = f"OAT={oa:.1f} RA={ra:.1f} OA flow={points.get('ahu_outdoor_air_flow', 0):.3f}"
        elif exp == "dat_within_2C":
            passed = abs(dat - sp) <= 2.0
            detail = f"|DAT-SP|={abs(dat-sp):.2f} °C"
        elif exp == "sap_between_400_1200":
            passed = 400 <= sap <= 1200
            detail = f"SAP={sap:.0f} Pa"
        elif exp == "vav_min_ratio":
            passed = vav >= 0.12
            detail = f"VAV flow={vav:.3f} m³/s"
        results.append(
            {
                "hook_id": hook["id"],
                "title": hook["title"],
                "passed": passed,
                "detail": detail,
                "roles_read": hook["reads"],
            }
        )
    return results