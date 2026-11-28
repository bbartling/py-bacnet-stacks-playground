import re

import pytest

from vibe26.idf_builder import (
    RUN_PERIOD_START_WEEKDAY,
    assert_run_period_idf26_valid,
    build_idf_from_rdf,
    representative_run_period_block,
)
from vibe26.rdf_model import load_rdf


def test_representative_run_period_no_invalid_enums():
    block = representative_run_period_block()
    assert "UseWeatherFile" not in block
    assert RUN_PERIOD_START_WEEKDAY in block
    assert "Yes;" not in block.split("VIBE26")[1] or block.count("Yes") == 0


def test_generated_idf_run_period_idf26_valid(tmp_path):
    model = load_rdf()
    idf = build_idf_from_rdf(model, tmp_path / "generated.idf")
    text = idf.read_text(encoding="utf-8")
    assert "Version,26.1" in text.replace(" ", "")
    assert_run_period_idf26_valid(text)
    assert "VIBE26 WEATHER SLICE" in text
    assert RUN_PERIOD_START_WEEKDAY in text
    assert "UseWeatherFile" not in text
    assert "Timestep,60;" in text
    assert len(re.findall(r"^\s*AirLoopHVAC,", text, re.M)) == 1
    assert len(re.findall(r"^\s*AirTerminal:SingleDuct:VAV:Reheat,\s*\n[ \t]+SPACE[^;\n]+,", text, re.M)) == 36
    assert len(re.findall(r"^\s*Zone,\s*SPACE[1-6]-1,", text, re.M)) == 6
    assert "SPACE5-1 ATU In Node" not in text
    assert "SPACE5-1 Reheat Branch" not in text


def test_invalid_run_period_raises():
    bad = "RunPeriod,\n  X,\n  1,1,2020,1,3,2020,\n  UseWeatherFile,\n  UseWeatherFile,\n  No,\n  Yes,\n  No,\n  No,\n  Yes;"
    with pytest.raises(ValueError, match="invalid token"):
        assert_run_period_idf26_valid(bad)