from vibe26.airside_tests import run_airside_suite
from vibe26.export_lab import load_lab_bundle
from vibe26.waterside_tests import run_waterside_suite


def test_airside_suite_acme():
    suite = run_airside_suite(load_lab_bundle())
    assert suite["domain"] == "airside"
    assert suite["recirc"]["passed"]
    assert suite["max_cool"]["passed"]


def test_waterside_suite_acme():
    suite = run_waterside_suite(load_lab_bundle())
    assert suite["domain"] == "waterside"
    assert suite["pump_curve_dp"]["passed"]
    assert suite["valve_stroke_max"]["passed"]