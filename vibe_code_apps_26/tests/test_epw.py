from pathlib import Path

import pytest

from vibe26.epw_validate import EpwValidationError, validate_epw_file
from vibe26.export_lab import DEFAULT_EPW

ROOT = Path(__file__).resolve().parents[1]


def test_bundled_epw_header_and_row_count():
    meta = validate_epw_file(DEFAULT_EPW)
    assert meta["periods"] == 2
    assert meta["hourly_rows"] == 48
    assert "ACME" in meta["location"]


def test_epw_data_periods_field_count(tmp_path):
    bad = tmp_path / "bad.epw"
    lines = DEFAULT_EPW.read_text(encoding="utf-8").splitlines()
    lines[7] = "DATA PERIODS,2,1,Winter,Friday,1/3,1/3,2,Summer,Wednesday,7/15,7/15"
    bad.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(EpwValidationError, match="field count"):
        validate_epw_file(bad)