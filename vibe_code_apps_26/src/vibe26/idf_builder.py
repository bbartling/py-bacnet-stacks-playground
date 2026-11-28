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


def _representative_week_run_period() -> str:
    return """
RunPeriod,
  VIBE26 REPRESENTATIVE WEEK,
  1,
  14,
  ,
  1,
  20,
  ,
  UseWeatherFile,
  UseWeatherFile,
  No,
  Yes,
  Yes,
  No,
  No,
  Yes;
"""


def build_idf_from_rdf(model: RdfModel, dest: Path) -> Path:
    """Write an autosized conceptual IDF; geometry stays 5Zone prototype surrogate."""
    text = BASE_IDF.read_text(encoding="utf-8", errors="replace")
    text, _ = _remove_run_periods(text)
    text = _representative_week_run_period() + "\n" + text
    header = (
        f"! Vibe26 RDF lab — conceptual autosize from {model.building_label}\n"
        f"! Nominal site area m2: {model.floor_area_m2:.1f} (prototype geometry surrogate)\n"
    )
    if "! Vibe26 RDF lab" not in text:
        text = header + text
    if "VIBE26 REPRESENTATIVE WEEK" not in text:
        text = text + _representative_week_run_period()
    if "Output:Variable,*,Fan Air Mass Flow Rate" not in text:
        text = text + "\n" + OUTPUT_BLOCK
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    return dest