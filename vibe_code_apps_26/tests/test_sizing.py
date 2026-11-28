from vibe26.sizing import _parse_eio, affinity_fan_curves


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