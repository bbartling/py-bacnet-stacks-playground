
from vibe26.rdf_model import load_rdf


def test_load_sample_rdf():
    model = load_rdf()
    assert 3000 < model.floor_area_m2 < 3500
    assert "ACME" in model.building_label
    assert len(model.points) >= 5
    tree = model.equipment_tree()
    assert tree["label"]