"""Server-side hook contract mirroring Open-FDD rule roles."""

from __future__ import annotations

from typing import Any

BUILTIN_HOOKS: list[dict[str, Any]] = [
    {
        "id": "hook_economizer_enable",
        "title": "Economizer enable when OA cool",
        "reads": ["outdoor_air_intake_temperature", "return_air_temperature", "outdoor_air_intake_damper_position"],
        "expect": "oa_damper_when_oat_below_return",
    },
    {
        "id": "hook_dat_reset",
        "title": "DAT tracks cooling setpoint",
        "reads": ["discharge_air_temperature", "discharge_air_temperature_setpoint"],
        "expect": "dat_within_2C",
    },
    {
        "id": "hook_static_pressure",
        "title": "Static pressure within control band",
        "reads": ["discharge_air_static_pressure"],
        "expect": "sap_between_400_1200",
    },
    {
        "id": "hook_vav_min_flow",
        "title": "VAV airflow above minimum",
        "reads": ["discharge_air_volume_flow_rate"],
        "expect": "vav_min_ratio",
    },
]


def evaluate_builtin_hooks(points: dict[str, float]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    oa = points.get("outdoor_air_intake_temperature") or points.get("mixed_air_temperature", 10)
    ra = points.get("return_air_temperature") or 22.0
    dat = points.get("discharge_air_temperature") or 13.0
    sp = points.get("discharge_air_temperature_setpoint") or 12.8
    sap = points.get("discharge_air_static_pressure") or 800.0
    vav = points.get("discharge_air_volume_flow_rate@SPACE1-1") or points.get("discharge_air_volume_flow_rate") or 0.3

    for hook in BUILTIN_HOOKS:
        passed = False
        detail = ""
        exp = hook["expect"]
        if exp == "oa_damper_when_oat_below_return":
            passed = (points.get("outdoor_air_intake_damper_position") or 0) > 10 if oa < ra else True
            detail = f"OAT={oa:.1f} RA={ra:.1f} OAD={points.get('outdoor_air_intake_damper_position', 0):.0f}%"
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