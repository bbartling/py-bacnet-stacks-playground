"""Point key helpers: Open-FDD role strings with optional zone disambiguation."""

from __future__ import annotations


def point_key(role: str, energyplus_zone: str | None = None) -> str:
    if energyplus_zone and role in {
        "zone_air_temperature",
        "discharge_air_volume_flow_rate",
        "terminal_unit_discharge_air_temperature",
        "terminal_unit_heating_valve_position_command",
    }:
        return f"{role}@{energyplus_zone}"
    return role


def zone_legacy_key(energyplus_zone: str) -> str:
    """UI trend grid compatibility."""
    return f"zone:{energyplus_zone}"