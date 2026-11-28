from vibe26.export_lab import build_lab_bundle, load_lab_bundle
from vibe26.functional_tests import run_ahu_recirc, run_functional_suite, run_vav_max_cool


def test_ahu_recirc_passes_on_fixture():
    bundle = load_lab_bundle()
    ev = run_ahu_recirc(bundle)
    assert ev.test_id == "ahu.recirc"
    assert ev.passed
    assert all(h["passed"] for h in ev.hooks)
    assert "0.00°C" not in ev.summary


def test_vav_max_cool_after_recirc():
    bundle = build_lab_bundle(None)
    recirc = run_ahu_recirc(bundle)
    mc = run_vav_max_cool(bundle, recirc=recirc)
    assert mc.passed
    assert "SPACE5-1" in mc.skipped


def test_functional_suite():
    suite = run_functional_suite(load_lab_bundle())
    assert suite["passed"]
    assert suite["recirc"]["passed"]
    assert suite["max_cool"]["passed"]