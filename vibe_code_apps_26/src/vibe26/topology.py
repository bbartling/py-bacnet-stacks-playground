"""Data-model-driven duct and piping graphs for schematic rendering."""

from __future__ import annotations

from typing import Any

from .functional_tests import NON_WRITABLE_VAV_ZONES, WRITABLE_VAV_ZONES


def _vav_zones(bundle: dict[str, Any]) -> list[str]:
    zones: list[str] = []
    seen: set[str] = set()

    def walk(node: dict[str, Any] | None) -> None:
        if not node:
            return
        t = str(node.get("type") or "")
        z = str(node.get("energyplus_zone") or "")
        if "VAV" in t.upper() and z and z not in seen:
            seen.add(z)
            zones.append(z)
        for ch in node.get("children") or []:
            walk(ch)

    walk(bundle.get("equipment_tree"))
    for z in list(WRITABLE_VAV_ZONES) + list(NON_WRITABLE_VAV_ZONES):
        if z not in seen:
            zones.append(z)
    return zones[:6]


def _read(role: str, kind: str, label: str = "") -> dict[str, str]:
    return {"role": role, "kind": kind, "label": label or kind}


def _node(
    nid: str,
    kind: str,
    x: float,
    y: float,
    *,
    label: str = "",
    readouts: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    return {
        "id": nid,
        "kind": kind,
        "label": label or nid,
        "x": x,
        "y": y,
        "readouts": readouts or [],
    }


def _edge(eid: str, from_id: str, to_id: str, path: str, *, medium: str, flow_role: str = "", temp_role: str = "") -> dict[str, Any]:
    return {
        "id": eid,
        "from": from_id,
        "to": to_id,
        "path": path,
        "medium": medium,
        "flow_role": flow_role,
        "temp_role": temp_role,
    }


def build_airside_topology(bundle: dict[str, Any]) -> dict[str, Any]:
    fan = (bundle.get("curves", {}).get("fans") or [{}])[0]
    zones = _vav_zones(bundle)
    nodes = [
        _node("oa", "damper", 50, 210, label="OA", readouts=[_read("outdoor_air_intake_damper_position", "percent", "OAD")]),
        _node("ra", "damper", 50, 300, label="RA", readouts=[_read("return_air_damper_position", "percent", "RAD")]),
        _node("ea", "damper", 50, 120, label="EA", readouts=[_read("exhaust_air_damper_position", "percent", "EAD")]),
        _node("mix", "mixing_box", 175, 255, label="Mixing", readouts=[_read("mixed_air_temperature", "temp_c", "MAT")]),
        _node("filt", "filter", 265, 255, label="Filter", readouts=[]),
        _node("dx", "coil_cool", 350, 255, label="DX coil", readouts=[_read("cooling_coil_command", "percent", "CC")]),
        _node("gas", "coil_heat", 435, 255, label="Gas heat", readouts=[_read("heating_coil_command", "percent", "HC")]),
        _node(
            "fan",
            "fan",
            530,
            255,
            label="Supply fan",
            readouts=[
                _read("supply_fan_command", "percent", "VFD"),
                _read("discharge_air_volume_flow_rate", "flow_m3s", "Q"),
            ],
        ),
        _node("static", "sensor", 640, 205, label="Duct SP", readouts=[_read("discharge_air_static_pressure", "pressure_pa", "SAP")]),
        _node("dat", "sensor", 640, 305, label="DAT", readouts=[_read("discharge_air_temperature", "temp_c", "DAT")]),
        _node("trunk", "duct", 730, 255, label="Trunk", readouts=[_read("discharge_air_volume_flow_rate", "flow_m3s", "Q")]),
    ]
    edges = [
        _edge("e-oa-mix", "oa", "mix", "M 80 210 L 150 235 L 175 250", medium="oa", flow_role="outdoor_air_intake_damper_position"),
        _edge("e-ra-mix", "ra", "mix", "M 80 300 L 150 270 L 175 260", medium="return", flow_role="return_air_damper_position"),
        _edge("e-mix-filt", "mix", "filt", "M 205 255 H 265", medium="supply", temp_role="mixed_air_temperature"),
        _edge("e-filt-dx", "filt", "dx", "M 290 255 H 350", medium="supply", temp_role="mixed_air_temperature"),
        _edge("e-dx-gas", "dx", "gas", "M 385 255 H 435", medium="supply", temp_role="discharge_air_temperature"),
        _edge("e-gas-fan", "gas", "fan", "M 460 255 H 530", medium="supply", temp_role="discharge_air_temperature"),
        _edge(
            "e-fan-trunk",
            "fan",
            "trunk",
            "M 565 255 H 730",
            medium="supply",
            flow_role="discharge_air_volume_flow_rate",
            temp_role="discharge_air_temperature",
        ),
    ]
    x0 = 820
    branch_w = 110
    for i, zone in enumerate(zones):
        vx = x0 + i * branch_w
        nid = f"vav-{zone}"
        short = zone.replace("SPACE", "S").replace("-1", "")
        nodes.append(
            _node(
                nid,
                "vav",
                vx,
                255,
                label=short,
                readouts=[
                    _read(f"discharge_air_volume_flow_rate@{zone}", "flow_m3s", "Q"),
                    _read(f"zone_air_temperature@{zone}", "temp_c", "ZT"),
                ],
            )
        )
        nodes.append(
            _node(
                f"rh-{zone}",
                "reheat",
                vx,
                355,
                label="RH",
                readouts=[_read(f"terminal_unit_heating_valve_position_command@{zone}", "percent", "VLV")],
            )
        )
        edges.append(
            _edge(
                f"e-trunk-{zone}",
                "trunk",
                nid,
                f"M 750 255 H {vx - 25} Q {vx} 255 {vx} 268",
                medium="supply",
                flow_role=f"vav_flow:{zone}",
                temp_role="discharge_air_temperature",
            )
        )
        edges.append(
            _edge(f"e-{zone}-rh", nid, f"rh-{zone}", f"M {vx} 278 L {vx} 340", medium="branch", temp_role=f"zone_air_temperature@{zone}")
        )
    design = float((fan.get("design") or {}).get("design_flow_m3s") or 7.19348)
    prov = fan.get("provenance") or fan.get("source") or "EnergyPlus"
    return {
        "domain": "airside",
        "claim": bundle.get("claim"),
        "provenance": prov,
        "design": {"fan_m3s": design},
        "nodes": nodes,
        "edges": edges,
        "viewBox": "0 96 1280 286",
        "vav_zones": zones,
    }


def build_waterside_topology(bundle: dict[str, Any]) -> dict[str, Any]:
    pump = (bundle.get("curves", {}).get("pumps") or [{}])[0]
    zones = _vav_zones(bundle)
    nodes = [
        _node(
            "boiler",
            "boiler",
            90,
            240,
            label="Boiler",
            readouts=[
                _read("boiler_operating_status", "status", "BLR"),
                _read("supply_hot_water_temperature", "temp_c", "HWS"),
            ],
        ),
        _node(
            "pump",
            "pump",
            250,
            240,
            label="HW pump",
            readouts=[
                _read("pump_command", "percent", "VFD"),
                _read("hw_loop_flow_m3s", "flow_ls", "Q"),
                _read("hw_differential_pressure_pa", "pressure_pa", "dP"),
            ],
        ),
        _node("sup_hdr", "header", 400, 200, label="HWS hdr", readouts=[_read("supply_hot_water_temperature", "temp_c", "T")]),
        _node("ret_hdr", "header", 400, 290, label="HWR hdr", readouts=[_read("return_hot_water_temperature", "temp_c", "T")]),
        _node("dp", "sensor", 480, 245, label="DP", readouts=[_read("hw_differential_pressure_pa", "pressure_pa", "dP")]),
        _node("bypass", "valve", 540, 320, label="Bypass", readouts=[_read("hw_bypass_valve_position", "percent", "BP")]),
    ]
    edges = [
        _edge("e-boi-pump", "boiler", "pump", "M 125 240 H 220", medium="hw_hot", flow_role="hw_loop_flow_m3s", temp_role="supply_hot_water_temperature"),
        _edge("e-pump-sup", "pump", "sup_hdr", "M 280 240 H 400", medium="hw_hot", flow_role="hw_loop_flow_m3s", temp_role="supply_hot_water_temperature"),
        _edge("e-ret-pump", "ret_hdr", "pump", "M 400 290 H 280 L 250 265", medium="hw_return", flow_role="hw_loop_flow_m3s", temp_role="return_hot_water_temperature"),
        _edge("e-dp-bridge", "sup_hdr", "dp", "M 420 205 L 475 235", medium="hw", flow_role="hw_differential_pressure_pa"),
        _edge("e-bypass-loop", "sup_hdr", "bypass", "M 430 200 Q 490 260 540 310", medium="bypass", flow_role="hw_bypass_valve_position"),
        _edge("e-bypass-ret", "bypass", "ret_hdr", "M 540 330 L 430 295", medium="bypass", flow_role="hw_bypass_valve_position"),
    ]
    x0 = 620
    branch_w = 100
    for i, zone in enumerate(zones):
        vx = x0 + i * branch_w
        short = zone.replace("SPACE", "S").replace("-1", "")
        nid = f"rhv-{zone}"
        nodes.append(
            _node(
                nid,
                "valve_2way",
                vx,
                200,
                label=f"RH {short}",
                readouts=[_read(f"terminal_unit_heating_valve_position_command@{zone}", "percent", "V")],
            )
        )
        edges.append(
            _edge(
                f"e-sup-{zone}",
                "sup_hdr",
                nid,
                f"M 430 200 H {vx - 18} Q {vx} 200 {vx} 210",
                medium="hw_hot",
                flow_role="hw_loop_flow_m3s",
                temp_role="supply_hot_water_temperature",
            )
        )
        edges.append(
            _edge(f"e-{zone}-ret", nid, "ret_hdr", f"M {vx} 225 L {vx} 275", medium="hw_return", flow_role="hw_loop_flow_m3s")
        )
    design = float((pump.get("design") or {}).get("design_flow_m3s") or 0.0118)
    return {
        "domain": "waterside",
        "claim": bundle.get("claim"),
        "provenance": pump.get("provenance") or "EnergyPlus",
        "design": {"pump_m3s": design},
        "nodes": nodes,
        "edges": edges,
        "viewBox": "0 166 1280 208",
        "vav_zones": zones,
    }