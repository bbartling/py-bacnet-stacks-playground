"""Patch prototype IDF for autosize + representative-week hourly outputs."""

from __future__ import annotations

import re
from pathlib import Path

from .rdf_model import PACKAGE_ROOT, RdfModel

BASE_IDF = PACKAGE_ROOT / "assets" / "prototype_office_vav.idf"

OUTPUT_BLOCK = """
Output:Variable,*,Fan Air Mass Flow Rate,Timestep;
Output:Variable,*,System Node Temperature,Timestep;
Output:Variable,*,System Node Pressure,Timestep;
Output:Variable,*,Air System Main Supply Duct Volume Flow Rate,Timestep;
Output:Variable,*,Zone Air Temperature,Timestep;
Output:Variable,*,Zone Air System Sensible Cooling Rate,Timestep;
Output:Variable,*,Zone Air System Sensible Heating Rate,Timestep;
Output:Variable,*,Terminal Unit Mixed Air Mass Flow Rate,Timestep;
Output:Variable,*,Zone Thermostat Cooling Setpoint Temperature,Timestep;
Output:Variable,*,Zone Thermostat Heating Setpoint Temperature,Timestep;
"""


def _remove_run_periods(text: str) -> tuple[str, int]:
    pattern = re.compile(r"(?ims)^\s*RunPeriod\s*,.*?;")
    return pattern.subn("", text)


# Matches bundled generic_tmy_slice.epw (2020-01-03, 24 h). Jan 3 2020 = Friday.
RUN_PERIOD_BEGIN = (1, 3, 2020)
RUN_PERIOD_END = (1, 3, 2020)
RUN_PERIOD_START_WEEKDAY = "Friday"

_RUN_PERIOD_INVALID_TOKENS = frozenset(
    {
        "UseWeatherFile",
        "useweatherfile",
    }
)


def representative_run_period_block() -> str:
    """EnergyPlus 26.x RunPeriod (no UseWeatherFile enums on day/holiday fields)."""
    bm, bd, by = RUN_PERIOD_BEGIN
    em, ed, ey = RUN_PERIOD_END
    return f"""
RunPeriod,
  VIBE26 WEATHER SLICE,
  {bm},
  {bd},
  {by},
  {em},
  {ed},
  {ey},
  {RUN_PERIOD_START_WEEKDAY},
  No,
  No,
  No,
  No,
  No;
"""


def _representative_week_run_period() -> str:
    return representative_run_period_block()


def assert_run_period_idf26_valid(text: str) -> None:
    """Raise if injected RunPeriod uses known-invalid 26.1 enum tokens."""
    m = re.search(r"(?ims)^\s*RunPeriod\s*,(.*?);", text)
    if not m:
        raise ValueError("RunPeriod object missing from IDF")
    body = m.group(1)
    for tok in _RUN_PERIOD_INVALID_TOKENS:
        if re.search(rf"\b{re.escape(tok)}\b", body, re.I):
            raise ValueError(f"RunPeriod contains invalid token: {tok}")
    if re.search(r"First Hour Interpolation Starting Values\s*,\s*Yes\b", text, re.I):
        raise ValueError("First Hour Interpolation Starting Values must not be Yes")


def build_idf_from_rdf(model: RdfModel, dest: Path) -> Path:
    """Write an autosized conceptual IDF; geometry stays 5Zone prototype surrogate."""
    text = BASE_IDF.read_text(encoding="utf-8", errors="replace")
    text, _ = _remove_run_periods(text)
    text = re.sub(r"(?m)^\s*Version\s*,\s*[\d.]+\s*;", "  Version,26.1;", text, count=1)
    text = re.sub(
        r"(?ms)^\s*Site:Location\s*,.*?;",
        """  Site:Location,
    ACME Lab City USA Custom,  !- Name
    40.00,                   !- Latitude {deg}
    -100.00,                 !- Longitude {deg}
    -7.00,                   !- Time Zone {hr}
    200.00;                  !- Elevation {m}
""",
        text,
        count=1,
    )
    text = _representative_week_run_period() + "\n" + text
    header = (
        f"! Vibe26 RDF lab — conceptual autosize from {model.building_label}\n"
        f"! Nominal site area m2: {model.floor_area_m2:.1f} (prototype geometry surrogate)\n"
    )
    if "! Vibe26 RDF lab" not in text:
        text = header + text
    if "VIBE26 WEATHER SLICE" not in text:
        text = text + _representative_week_run_period()
    assert_run_period_idf26_valid(text)
    if "Output:Variable,*,Fan Air Mass Flow Rate" not in text:
        text = text + "\n" + OUTPUT_BLOCK
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    return dest