from vibe26.export_lab import load_lab_bundle
from vibe26.topology import build_airside_topology, build_waterside_topology


def test_airside_topology_from_bundle():
    bundle = load_lab_bundle()
    topo = build_airside_topology(bundle)
    assert topo["domain"] == "airside"
    assert topo["provenance"]
    assert any(n["kind"] == "fan" for n in topo["nodes"])
    assert len(topo["edges"]) >= 8
    assert topo["vav_zones"]


def test_waterside_topology_from_bundle():
    bundle = load_lab_bundle()
    topo = build_waterside_topology(bundle)
    assert topo["domain"] == "waterside"
    assert any(n["kind"] == "pump" for n in topo["nodes"])
    assert any(n["kind"] == "boiler" for n in topo["nodes"])