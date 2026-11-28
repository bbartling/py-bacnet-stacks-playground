"""Build the ACME topology surrogate for EnergyPlus sizing and minute reporting."""

from __future__ import annotations

import re
from pathlib import Path

from .rdf_model import PACKAGE_ROOT, RdfModel, terminal_inventory

BASE_IDF = PACKAGE_ROOT / "assets" / "prototype_office_vav.idf"

OUTPUT_BLOCK = """
Output:Variable,*,Fan Air Mass Flow Rate,Timestep;
Output:Variable,*,System Node Current Density Volume Flow Rate,Timestep;
Output:Variable,*,System Node Setpoint Temperature,Timestep;
Output:Variable,*,Site Outdoor Air Drybulb Temperature,Timestep;
Output:Variable,*,System Node Temperature,Timestep;
Output:Variable,*,System Node Pressure,Timestep;
Output:Variable,*,Zone Air Temperature,Timestep;
Output:Variable,*,Zone Air System Sensible Cooling Rate,Timestep;
Output:Variable,*,Zone Air System Sensible Heating Rate,Timestep;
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


_IDF_OBJECT = re.compile(r"(?m)^[ 	]*([A-Za-z][\w: ]*),[^;]*;")


def _acme_topology(text: str, model: RdfModel) -> str:
    """Keep four served zones and represent two unmapped zones as free-floating."""
    zones = {eq.uri: eq.energyplus_zone for eq in model.equipment.values() if eq.brick_type == "HVAC_Zone"}
    terminals = {eq.uri for eq in model.equipment.values() if eq.brick_type == "VAV_Box"}
    served = {
        zones[target]
        for source, target in model.feeds
        if target in zones and source in terminals
    }
    expected = {f"SPACE{i}-1" for i in range(1, 7)}
    if (
        len(zones) != 6 or set(zones.values()) != expected
        or served != {f"SPACE{i}-1" for i in range(1, 5)}
    ):
        raise ValueError("The ACME surrogate requires six distinct zone keys and VAVs serving SPACE1-1 through SPACE4-1")
    if sum(eq.brick_type == "RoofTop_AHU" for eq in model.equipment.values()) != 1:
        raise ValueError("The ACME surrogate requires one rooftop AHU")

    unserved = "SPACE5-1"
    added = "SPACE6-1"
    remove_types = {
        "Sizing:Zone", "DesignSpecification:OutdoorAir", "ZoneHVAC:EquipmentConnections",
        "ZoneControl:Thermostat", "ZoneHVAC:EquipmentList", "ZoneHVAC:AirDistributionUnit",
        "AirTerminal:SingleDuct:VAV:Reheat", "Coil:Heating:Water", "Branch",
    }
    remove_fields = {f"{unserved} Out Node", f"{unserved} ATU In Node", f"{unserved} Reheat Branch"}
    surrogate = []

    def rewrite(match: re.Match[str]) -> str:
        original = match.group()
        kind = match[1]
        fields = [v.strip() for v in re.sub(r"!.*", "", original)[:-1].split(",")]
        name = fields[1]
        if kind in remove_types and unserved in name:
            return ""
        if kind == "Zone" and name == unserved:
            # Geometry is relative to the zone origin. Place the extra surrogate
            # clear of the prototype and give it its own thermal boundary.
            surrogate.append([kind, added, fields[2], "35", *fields[4:]])
        if kind == "BuildingSurface:Detailed" and fields[4] == unserved:
            copy = fields.copy()
            copy[1] = f"{added} {name}"
            copy[4] = added
            if copy[2] == "CEILING":
                copy[2:4] = ["ROOF", "ROOF-1"]
            if copy[6] == "Surface":
                copy[6:10] = ["Outdoors", "", "SunExposed", "WindExposed"]
            surrogate.append(copy)
        if kind == "Lights" and fields[2] == unserved:
            fields[8] = "0"  # The free-floating zone has no return-air node.
            return _format_idf(fields)
        if remove_fields.intersection(fields):
            return _format_idf([field for field in fields if field not in remove_fields])
        if kind == "Timestep":
            return "Timestep,60;"
        return original

    adapted = _IDF_OBJECT.sub(rewrite, text)
    if len(surrogate) != 7:
        raise ValueError("Expected one prototype zone and six faces for the sixth ACME zone")
    return adapted + "\n" + "\n".join(_format_idf(fields) for fields in surrogate)


def _format_idf(fields: list[str]) -> str:
    return ",\n  ".join(fields) + ";"


def _expand_terminal_branches(text: str, model: RdfModel, sizing: dict | None) -> str:
    inventory = terminal_inventory(model)
    prefixes = {}
    for terminal in inventory:
        prefixes.setdefault(terminal["zone"], []).append(terminal["outlet_node"].removesuffix(" In Node"))

    branch_types = {"AirTerminal:SingleDuct:VAV:Reheat", "ZoneHVAC:AirDistributionUnit",
                    "Coil:Heating:Water", "Branch"}
    extensible = {"AirLoopHVAC:ZoneSplitter", "BranchList", "Connector:Splitter", "Connector:Mixer"}
    inlet_lists = []
    design_flows = {}
    fan_flow = None
    oa_limits = {}
    for component in (sizing or {}).get("components", []):
        if (
            component["object_type"] == "AirTerminal:SingleDuct:VAV:Reheat"
            and component["description"].startswith("Design Size Maximum Air Flow Rate")
        ):
            design_flows[component["name"].split()[0]] = component["value"]
        if component["name"] == "SUPPLY FAN 1" and component["description"].startswith("Design Size Maximum Flow Rate"):
            fan_flow = component["value"]
        if component["name"] == "OA CONTROLLER 1" and component["value"] is not None:
            oa_limits[component["description"].split(" [", 1)[0]] = str(component["value"])
    if sizing is not None and (not fan_flow or fan_flow <= 0):
        raise ValueError("No positive sizing airflow for the rooftop fan")

    def rewrite(match: re.Match[str]) -> str:
        original = match.group()
        kind = match[1]
        if kind not in branch_types | extensible | {
            "ZoneHVAC:EquipmentConnections", "ZoneHVAC:EquipmentList", "Fan:VariableVolume", "AirLoopHVAC",
            "Controller:OutdoorAir"
        }:
            return original
        fields = [value.strip() for value in re.sub(r"!.*", "", original)[:-1].split(",")]
        name = fields[1]
        if fan_flow and kind == "Fan:VariableVolume" and name == "Supply Fan 1":
            fields[5] = str(fan_flow)
            return _format_idf(fields)
        if fan_flow and kind == "AirLoopHVAC" and name == "VAV Sys 1":
            fields[4] = str(fan_flow)
            return _format_idf(fields)
        if sizing is not None and kind == "Controller:OutdoorAir" and name == "OA Controller 1":
            fields[6] = oa_limits["Minimum Outdoor Air Flow Rate"]
            fields[7] = oa_limits["Maximum Outdoor Air Flow Rate"]
            return _format_idf(fields)
        zone = name.split(" ", 1)[0]
        if zone in prefixes:
            group = prefixes[zone]
            if kind in branch_types:
                if kind == "AirTerminal:SingleDuct:VAV:Reheat" and sizing is not None:
                    group_flow = design_flows.get(zone)
                    if not group_flow or group_flow <= 0:
                        raise ValueError(f"No positive sizing airflow for {zone}")
                    fields[5] = f"{group_flow / len(group):.10g}"
                return "\n".join(_format_idf([field.replace(zone, prefix) for field in fields]) for prefix in group)
            if kind == "ZoneHVAC:EquipmentConnections":
                fields[3] = f"{zone} Terminal Inlets"
                inlet_lists.append(_format_idf(["NodeList", fields[3], *(f"{p} In Node" for p in group)]))
                return _format_idf(fields)
            if kind == "ZoneHVAC:EquipmentList":
                fields = fields[:3]
                fields[2] = "UniformLoad"
                for sequence, prefix in enumerate(group, 1):
                    fields.extend(["ZoneHVAC:AirDistributionUnit", f"{prefix} ATU", str(sequence), str(sequence), "", ""])
                return _format_idf(fields)
        if kind in extensible:
            expanded = []
            for field in fields:
                zone = field.split(" ", 1)[0]
                if zone in prefixes and field in {f"{zone} ATU In Node", f"{zone} Reheat Branch"}:
                    expanded.extend(field.replace(zone, prefix) for prefix in prefixes[zone])
                else:
                    expanded.append(field)
            if expanded != fields:
                return _format_idf(expanded)
        return original

    result = _IDF_OBJECT.sub(rewrite, text)
    return result + "\n" + "\n".join(inlet_lists)


def build_idf_from_rdf(
    model: RdfModel, dest: Path, *, sizing: dict | None = None, sizing_pass: bool = False,
) -> Path:
    """Write an autosized ACME topology surrogate with a one-minute zone timestep."""
    text = BASE_IDF.read_text(encoding="utf-8", errors="replace")
    text = _acme_topology(text, model)
    if not sizing_pass:
        text = _expand_terminal_branches(text, model, sizing)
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