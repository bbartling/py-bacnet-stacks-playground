"""Open-FDD role vocabulary (release/5.0.22) used by Vibe 26 replay + hook harness."""

from __future__ import annotations

OPENFDD_RELEASE = "5.0.22"

# Canonical role ids from roles/openfdd-roles.json (rule_input roles used in this lab).
ROLE_UNITS_SI: dict[str, str] = {
    "discharge_air_temperature": "°C",
    "discharge_air_temperature_setpoint": "°C",
    "mixed_air_temperature": "°C",
    "return_air_temperature": "°C",
    "outdoor_air_intake_temperature": "°C",
    "discharge_air_static_pressure": "Pa",
    "discharge_air_volume_flow_rate": "m³/s",
    "discharge_air_volume_flow_rate_setpoint": "m³/s",
    "supply_fan_command": "1",
    "supply_fan_operating_status": "1",
    "outdoor_air_intake_damper_position": "%",
    "terminal_unit_discharge_air_temperature": "°C",
    "terminal_unit_heating_valve_position_command": "%",
    "zone_air_temperature": "°C",
    "occupancy_status": "1",
}

# Roles referenced by bundled functional / SQL-style checks (see sql/fdd/registry.yaml).
LAB_RULE_ROLES: tuple[str, ...] = (
    "discharge_air_temperature",
    "discharge_air_temperature_setpoint",
    "mixed_air_temperature",
    "return_air_temperature",
    "outdoor_air_intake_temperature",
    "discharge_air_static_pressure",
    "discharge_air_volume_flow_rate",
    "supply_fan_command",
    "outdoor_air_intake_damper_position",
    "terminal_unit_discharge_air_temperature",
    "terminal_unit_heating_valve_position_command",
    "zone_air_temperature",
    "occupancy_status",
)

# 223P grounding gaps for this RTU+VAV lab (Haystack markers used until s223 export matures).
ROLE_223P_GAPS: list[str] = [
    "terminal_unit_heating_valve_position_command — Haystack reheat markers only; s223 terminal reheat valve role pending in site export.",
    "outdoor_air_intake_damper_position — derived from economizer fraction in sim; physical damper position sensor not in Alfalfa E+ export.",
    "occupancy_status — not in EnergyPlus replay slice; functional tests default to occupied=1 unless injected.",
    "supply_fan_command — replay stores 0–1 command; Open-FDD registry notes percent 0–100 for some damper roles; fan uses normalized command in FAN-RUNTIME-HOURS.",
]