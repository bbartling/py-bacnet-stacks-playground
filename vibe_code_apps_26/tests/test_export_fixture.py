from pathlib import Path

from vibe26.export_lab import build_lab_bundle, write_lab_bundle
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