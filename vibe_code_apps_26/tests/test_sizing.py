from pathlib import Path

import pytest

from vibe26.export_lab import load_lab_bundle
from vibe26.sizing import (
    _parse_eio,
    affinity_fan_curves,
    affinity_pump_curves,
    affinity_scale_curve,
    curve_is_falling_with_flow,
    intersect_curves,
    operating_point_from_curves,
    operating_point_residual,
    parse_sizing_inventory,
)


def test_parse_sizing_inventory_failed_on_bad_returncode(tmp_path):
    eio = tmp_path / "eplusout.eio"
    eio.write_text(
        "Zone Sizing Information, SPACE1-1, Sensible Cooling, 1000, 1000, 0.42, 0.42\n",
        encoding="utf-8",
    )
    inv = parse_sizing_inventory(tmp_path, sim_returncode=1)
    assert inv["status"] == "FAILED"
    assert inv["zones"] == []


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


@pytest.mark.parametrize("speed", [0.45, 0.85, 1.0])
def test_fan_operating_point_on_both_curves(speed: float):
    fan_c = affinity_fan_curves(2.485, 600.0, 4800.0)
    op = operating_point_from_curves(
        fan_c["flow_vs_pressure"],
        fan_c["system_curve"],
        y_key="pressure_pa",
        speed_ratio=speed,
    )
    assert op is not None
    scaled = affinity_scale_curve(fan_c["flow_vs_pressure"], speed, "pressure_pa")
    assert operating_point_residual(op, scaled, fan_c["system_curve"], y_key="pressure_pa") < 0.01


@pytest.mark.parametrize("speed", [0.42, 0.65, 0.88])
def test_pump_operating_point_on_both_curves(speed: float):
    pump_c = affinity_pump_curves(0.0118, 128_000.0, 850.0)
    op = operating_point_from_curves(
        pump_c["flow_vs_head"],
        pump_c["system_curve"],
        y_key="head_pa",
        speed_ratio=speed,
    )
    assert op is not None
    scaled = affinity_scale_curve(pump_c["flow_vs_head"], speed, "head_pa")
    assert operating_point_residual(op, scaled, pump_c["system_curve"], y_key="head_pa") < 0.01


def test_lab_bundle_fan_pump_operating_points_residual():
    bundle = load_lab_bundle(Path(__file__).resolve().parents[1] / "fixtures" / "lab_bundle.json")
    fan = (bundle.get("curves", {}).get("fans") or [{}])[0]
    pump = (bundle.get("curves", {}).get("pumps") or [{}])[0]
    fop = operating_point_from_curves(
        fan.get("flow_vs_pressure") or [],
        fan.get("system_curve") or [],
        y_key="pressure_pa",
        speed_ratio=0.85,
    )
    pop = operating_point_from_curves(
        pump.get("flow_vs_head") or [],
        pump.get("system_curve") or [],
        y_key="head_pa",
        speed_ratio=0.45,
    )
    assert fop and pop
    f_scaled = affinity_scale_curve(fan["flow_vs_pressure"], 0.85, "pressure_pa")
    p_scaled = affinity_scale_curve(pump["flow_vs_head"], 0.45, "head_pa")
    assert operating_point_residual(fop, f_scaled, fan["system_curve"], y_key="pressure_pa") < 0.01
    assert operating_point_residual(pop, p_scaled, pump["system_curve"], y_key="head_pa") < 0.01