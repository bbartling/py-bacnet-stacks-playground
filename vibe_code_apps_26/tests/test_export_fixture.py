from pathlib import Path

from vibe26.export_lab import build_lab_bundle, load_lab_bundle, write_lab_bundle
from vibe26.fdd_rules import run_all_rules


def test_build_fixture_bundle(tmp_path: Path):
    bundle = build_lab_bundle(None)
    dest = tmp_path / "lab_bundle.json"
    write_lab_bundle(bundle, dest)
    assert dest.is_file()
    assert bundle["curves"]["fans"]
    assert len(bundle["timeseries"]["series"]) >= 5
    results = run_all_rules(bundle)
    assert len(results) == 5


def test_committed_bundle_uses_alfalfa_replay():
    bundle = load_lab_bundle()
    assert bundle["claim"] == "ALFALFA_GENERIC_OFFICE_VAV_PR16"
    dat = next(s for s in bundle["timeseries"]["series"] if s["role"] == "discharge_air_temperature")
    assert bundle["timeseries"].get("interval_minutes") == 1
    assert len(dat["values"]) == 1440
    flow = next(s for s in bundle["timeseries"]["series"] if s["role"] == "discharge_air_volume_flow_rate" and not s.get("energyplus_zone"))
    assert max(flow["values"]) < 20.0