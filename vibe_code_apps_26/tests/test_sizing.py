from vibe26.sizing import (
    _parse_eio,
    affinity_fan_curves,
    affinity_pump_curves,
    curve_is_falling_with_flow,
    intersect_curves,
)


def test_parse_eio_minimal():
    text = """
Zone Sizing Information, SPACE1-1, Sensible Cooling, 1000, 1000, 0.42, 0.42
Component Sizing Information, Fan:VariableVolume, SUPPLY FAN 1, Design Size Maximum Flow Rate, 2.5
"""
    inv = _parse_eio(text)
    assert inv["zones"][0]["zone"] == "SPACE1-1"
    assert inv["components"][0]["value"] == 2.5
    curves = affinity_fan_curves(2.5, 600, 4800, points=5)
    assert len(curves["flow_vs_pressure"]) == 5


def test_pump_head_falls_system_rises():
    curves = affinity_pump_curves(0.0118, 128_000, 850, points=8)
    pump = curves["flow_vs_head"]
    system = curves["system_curve"]
    assert pump[0]["head_pa"] > pump[-1]["head_pa"]
    assert system[-1]["head_pa"] > system[0]["head_pa"]
    assert curve_is_falling_with_flow(pump, "head_pa")
    op = intersect_curves(pump, system, y_key="head_pa")
    assert op is not None
    assert 0 <= op["flow_m3s"] <= 0.0118 * 1.2


def test_fan_pressure_falls_with_vfd_families():
    curves = affinity_fan_curves(2.48, 600, 4800, points=8)
    fan = curves["flow_vs_pressure"]
    assert fan[0]["pressure_pa"] > fan[-1]["pressure_pa"]
    assert curves["system_curve"][-1]["pressure_pa"] > curves["system_curve"][0]["pressure_pa"]
    assert len(curves.get("vfd_speed_curves") or []) == 3