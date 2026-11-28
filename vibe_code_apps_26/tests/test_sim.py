from pathlib import Path

from fastapi.testclient import TestClient

from vibe26.api import create_app
from vibe26.export_lab import build_lab_bundle, write_lab_bundle


def test_sim_fault_and_hooks(tmp_path: Path):
    bundle_path = tmp_path / "lab_bundle.json"
    write_lab_bundle(build_lab_bundle(None), bundle_path)
    client = TestClient(create_app(bundle_path, auto_tick=False))
    st = client.get("/api/sim/state").json()
    assert "points" in st
    client.post("/api/sim/fault", json={"fault_id": "fan_vfd_fault", "active": True})
    st2 = client.get("/api/sim/state").json()
    assert "fan_vfd_fault" in st2["faults_active"]
    hooks = client.post("/api/hooks/run").json()
    assert "results" in hooks
    missions = client.get("/api/missions").json()
    assert len(missions["results"]) >= 5