from pathlib import Path

from fastapi.testclient import TestClient

from vibe26.api import create_app
from vibe26.export_lab import build_lab_bundle, write_lab_bundle


def test_dashboard_api(tmp_path: Path):
    bundle_path = tmp_path / "lab_bundle.json"
    write_lab_bundle(build_lab_bundle(None), bundle_path)
    client = TestClient(create_app(bundle_path))
    assert client.get("/healthz").json()["ok"]
    body = client.get("/api/bundle").json()
    assert body["version"] == "1"
    fdd = client.get("/api/fdd").json()
    assert "results" in fdd
    sim = client.get("/api/sim/state").json()
    assert sim["claim"]
    assert client.get("/").status_code == 200
    assert client.get("/airside").status_code == 200
    assert client.get("/waterside").status_code == 200
    air = client.get("/api/airside/state").json()
    assert air["domain"] == "airside"
    assert air["topology"]["nodes"]
    water = client.get("/api/waterside/state").json()
    assert water["domain"] == "waterside"
    suite_air = client.post("/api/airside/tests/run").json()
    assert "recirc" in suite_air
    suite_w = client.post("/api/waterside/tests/run").json()
    assert "pump_curve_dp" in suite_w