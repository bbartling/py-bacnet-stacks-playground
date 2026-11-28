"""Load Brick / Haystack-tagged RDF and build equipment trees + point map."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from rdflib import Graph, Namespace, URIRef
from rdflib.namespace import RDF, RDFS

BRICK = Namespace("https://brickschema.org/schema/Brick#")
EX = Namespace("https://example.lab/vibe26/generic-office#")
OFDD_ROLE = URIRef(str(EX) + "ofddRole")

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RDF = PACKAGE_ROOT / "model" / "acme_building.ttl"


@dataclass
class RdfPoint:
    uri: str
    label: str
    role: str
    unit: str
    energyplus_key: str
    energyplus_variable: str
    energyplus_zone: str
    design_value_si: float | None = None


@dataclass
class RdfEquipment:
    uri: str
    label: str
    brick_type: str
    children: list[str] = field(default_factory=list)
    points: list[str] = field(default_factory=list)
    energyplus_zone: str = ""


@dataclass
class RdfModel:
    building_uri: str
    building_label: str
    floor_area_m2: float
    equipment: dict[str, RdfEquipment]
    points: dict[str, RdfPoint]
    feeds: list[tuple[str, str]]
    climate_zone: str = ""
    vav_terminal_count: int = 0
    floor_area_sqft: float | None = None

    def site_metadata(self) -> dict[str, Any]:
        sqft = self.floor_area_sqft
        if sqft is None and self.floor_area_m2:
            sqft = round(self.floor_area_m2 * 10.7639)
        return {
            "building_uri": self.building_uri,
            "building_label": self.building_label,
            "floor_area_m2": self.floor_area_m2,
            "floor_area_sqft": sqft,
            "climate_zone": self.climate_zone or None,
            "vav_terminal_count": self.vav_terminal_count or None,
        }

    def equipment_tree(self) -> dict[str, Any]:
        def node(uri: str) -> dict[str, Any]:
            eq = self.equipment[uri]
            return {
                "uri": uri,
                "label": eq.label,
                "type": eq.brick_type,
                "energyplus_zone": eq.energyplus_zone or None,
                "points": [self.points[p].__dict__ for p in eq.points if p in self.points],
                "children": [node(c) for c in eq.children if c in self.equipment],
            }

        return node(self.building_uri)


def _local_name(uri: str) -> str:
    if "#" in uri:
        return unquote(uri.rsplit("#", 1)[-1])
    return unquote(uri.rsplit("/", 1)[-1])


def _literal_float(g: Graph, subj: URIRef, pred: URIRef) -> float | None:
    for _s, _p, o in g.triples((subj, pred, None)):
        try:
            return float(o)
        except (TypeError, ValueError):
            try:
                return float(str(o).split("^", 1)[0])
            except ValueError:
                return None
    return None


def load_rdf(path: Path | None = None) -> RdfModel:
    path = Path(path or DEFAULT_RDF)
    g = Graph()
    g.parse(path, format="turtle")
    g.bind("brick", BRICK)
    g.bind("ex", EX)

    building = None
    for s, _p, o in g.triples((None, RDF.type, BRICK.Building)):
        building = s
        break
    if building is None:
        raise ValueError(f"No brick:Building in {path}")

    label = ""
    for _s, _p, o in g.triples((building, RDFS.label, None)):
        label = str(o)
        break

    floor_area_m2 = _literal_float(g, building, EX.grossAreaM2) or 3158.7
    floor_area_sqft = _literal_float(g, building, EX.floorArea)
    climate_zone = ""
    vav_count = 0
    for _s, _p, o in g.triples((building, EX.climateZone, None)):
        climate_zone = str(o)
    vav_lit = _literal_float(g, building, EX.vavTerminalCount)
    if vav_lit is not None:
        vav_count = int(vav_lit)

    equipment: dict[str, RdfEquipment] = {}
    points: dict[str, RdfPoint] = {}
    feeds: list[tuple[str, str]] = []

    for s, _p, o in g.triples((None, RDF.type, None)):
        if not isinstance(o, URIRef):
            continue
        if str(o).startswith(str(BRICK)):
            uri = str(s)
            if uri in equipment:
                continue
            eq_label = next((str(lbl) for _s, _p, lbl in g.triples((s, RDFS.label, None))), _local_name(uri))
            brick_type = _local_name(str(o))
            ep_zone = ""
            for _s, _p, z in g.triples((s, EX.energyplusZone, None)):
                ep_zone = str(z)
            equipment[uri] = RdfEquipment(
                uri=uri,
                label=eq_label,
                brick_type=brick_type,
                energyplus_zone=ep_zone,
            )

    for s, _p, o in g.triples((None, BRICK.hasPart, None)):
        parent, child = str(s), str(o)
        if parent in equipment and child in equipment:
            equipment[parent].children.append(child)

    for s, _p, o in g.triples((None, BRICK.hasPoint, None)):
        parent, child = str(s), str(o)
        if parent in equipment:
            equipment[parent].points.append(child)

    for s, _p, o in g.triples((None, BRICK.feeds, None)):
        feeds.append((str(s), str(o)))

    for s, _p, o in g.triples((None, RDF.type, None)):
        type_name = _local_name(str(o))
        if not (
            str(o).startswith(str(BRICK))
            and any(tag in type_name for tag in ("Sensor", "Setpoint", "Command", "Parameter", "Status"))
        ):
            continue
        uri = str(s)
        if uri in points:
            continue
        pt_label = next((str(lbl) for _s, _p, lbl in g.triples((s, RDFS.label, None))), _local_name(uri))
        role = next((str(r) for _s, _p, r in g.triples((s, OFDD_ROLE, None))), "")
        if not role:
            role = next((str(r) for _s, _p, r in g.triples((s, EX.role, None))), "")
        ep_key = next((str(r) for _s, _p, r in g.triples((s, EX.energyplusKey, None))), "")
        ep_var = next((str(r) for _s, _p, r in g.triples((s, EX.energyplusVariable, None))), "")
        ep_zone = next((str(r) for _s, _p, r in g.triples((s, EX.energyplusZone, None))), "")
        design = _literal_float(g, s, EX.designValue)
        points[uri] = RdfPoint(
            uri=uri,
            label=pt_label,
            role=role or _local_name(uri),
            unit="",
            energyplus_key=ep_key,
            energyplus_variable=ep_var,
            energyplus_zone=ep_zone,
            design_value_si=design,
        )

    equipment[str(building)] = RdfEquipment(
        uri=str(building),
        label=label or "ACME Building",
        brick_type="Building",
    )

    # attach floors under building
    for s, _p, o in g.triples((building, BRICK.hasPart, None)):
        child = str(o)
        if child in equipment:
            equipment[str(building)].children.append(child)

    return RdfModel(
        building_uri=str(building),
        building_label=label or "ACME Building",
        floor_area_m2=floor_area_m2,
        equipment=equipment,
        points=points,
        feeds=feeds,
        climate_zone=climate_zone,
        vav_terminal_count=vav_count,
        floor_area_sqft=floor_area_sqft,
    )


def write_equipment_tree_json(model: RdfModel, dest: Path) -> None:
    dest.write_text(json.dumps(model.equipment_tree(), indent=2), encoding="utf-8")

def terminal_inventory(model: RdfModel) -> list[dict[str, str]]:
    """Expand the declared count evenly across mapped zones when inventory is incomplete."""
    groups: dict[str, list[tuple[RdfEquipment, RdfEquipment]]] = {}
    assigned = set()
    for source, target in sorted(model.feeds):
        terminal = model.equipment.get(source)
        zone = model.equipment.get(target)
        if terminal and terminal.brick_type == "VAV_Box" and zone and zone.energyplus_zone:
            if source in assigned:
                raise ValueError(f"VAV has multiple zone assignments: {terminal.label}")
            assigned.add(source)
            groups.setdefault(zone.energyplus_zone, []).append((terminal, zone))
    if not groups:
        raise ValueError("No VAV assignments with EnergyPlus zone mappings")
    declared = model.vav_terminal_count or len(assigned)
    if declared < len(assigned):
        raise ValueError("The declared VAV count is smaller than the mapped inventory")
    base, remainder = divmod(declared - len(assigned), len(groups))
    inventory = []
    for index, (zone_key, mapped) in enumerate(sorted(groups.items())):
        count = len(mapped) + base + (index < remainder)
        for slot in range(count):
            terminal, zone = mapped[min(slot, len(mapped) - 1)]
            explicit = slot < len(mapped)
            key = zone_key if slot == 0 else f"{zone_key} VAV {slot + 1:02d}"
            inventory.append({
                "id": f"VAV-{len(inventory) + 1:02d}",
                "zone": zone_key,
                "zone_label": zone.label,
                "outlet_node": f"{key} In Node",
                "source": "rdf_mapping" if explicit else "assumed_assignment",
                "terminal_uri": terminal.uri if explicit else "",
                "terminal_label": terminal.label if explicit else "",
            })
    return inventory
