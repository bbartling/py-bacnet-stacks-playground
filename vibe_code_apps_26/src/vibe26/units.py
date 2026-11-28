"""SI-first units with optional imperial display."""

from __future__ import annotations

from typing import Literal

UnitFamily = Literal["si", "imperial"]


def c_to_f(value_c: float) -> float:
    return value_c * 9.0 / 5.0 + 32.0


def f_to_c(value_f: float) -> float:
    return (value_f - 32.0) * 5.0 / 9.0


def m3s_to_cfm(flow_m3s: float) -> float:
    return flow_m3s * 2118.88


def pa_to_inwg(pressure_pa: float) -> float:
    return pressure_pa * 0.00401463


def w_to_hp(power_w: float) -> float:
    return power_w / 745.7


def format_temp(value_c: float, family: UnitFamily = "si") -> tuple[float, str]:
    if family == "imperial":
        return c_to_f(value_c), "°F"
    return value_c, "°C"


def format_flow(value_m3s: float, family: UnitFamily = "si") -> tuple[float, str]:
    if family == "imperial":
        return m3s_to_cfm(value_m3s), "cfm"
    return value_m3s, "m³/s"


def format_pressure(value_pa: float, family: UnitFamily = "si") -> tuple[float, str]:
    if family == "imperial":
        return pa_to_inwg(value_pa), "in w.g."
    return value_pa, "Pa"