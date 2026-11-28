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
    return zones[:8]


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


def _zone_label(zone: str) -> str:
    return zone.replace("SPACE", "S").replace("-1", "")


def _vav_positions(n: int, *, x0: float = 140, y1: float = 470, y2: float = 580, cols: int = 6, gap: float = 158) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for i in range(n):
        row = 0 if i < cols else 1
        col = i if i < cols else i - cols
        x = x0 + col * gap
        y = y1 if row == 0 else y2
        out.append((x, y))
    return out


def build_airside_topology(bundle: dict[str, Any]) -> dict[str, Any]:
    fan = (bundle.get("curves", {}).get("fans") or [{}])[0]
    zones = _vav_zones(bundle)
    train_y = 155
    trunk_y = 310
    nodes = [
        _node("ea", "damper", 88, 95, label="EA", readouts=[_read("exhaust_air_damper_position", "percent", "EAD")]),
        _node("oa", "damper", 88, 195, label="OA", readouts=[_read("outdoor_air_intake_damper_position", "percent", "OAD")]),
        _node("ra", "damper", 88, 295, label="RA", readouts=[_read("return_air_damper_position", "percent", "RAD")]),
        _node("mix", "mixing_box", 200, 205, label="Mixing", readouts=[_read("mixed_air_temperature", "temp_c", "MAT")]),
        _node("filt", "filter", 310, train_y, label="Filter", readouts=[]),
        _node("dx", "coil_cool", 420, train_y, label="DX coil", readouts=[_read("cooling_coil_command", "percent", "CC")]),
        _node("gas", "coil_heat", 530, train_y, label="Gas heat", readouts=[_read("heating_coil_command", "percent", "HC")]),
        _node(
            "fan",
            "fan",
            650,
            train_y,
            label="Supply fan",
            readouts=[
                _read("supply_fan_command", "percent", "VFD"),
                _read("discharge_air_volume_flow_rate", "flow_m3s", "Q"),
            ],
        ),
        _node("static", "sensor", 780, 95, label="Duct SP", readouts=[_read("discharge_air_static_pressure", "pressure_pa", "SAP")]),
        _node("dat", "sensor", 780, 235, label="DAT", readouts=[_read("discharge_air_temperature", "temp_c", "DAT")]),
        _node("tee", "duct", 870, train_y, label="Trunk", readouts=[_read("discharge_air_volume_flow_rate", "flow_m3s", "Q")]),
    ]
    edges = [
        _edge("e-ea-mix", "ea", "mix", "M 115 95 L 165 150 L 185 190", medium="oa", flow_role="outdoor_air_intake_damper_position"),
        _edge("e-oa-mix", "oa", "mix", "M 115 195 L 165 195 L 185 200", medium="oa", flow_role="outdoor_air_intake_damper_position"),
        _edge("e-ra-mix", "ra", "mix", "M 115 295 L 165 240 L 185 215", medium="return", flow_role="return_air_damper_position"),
        _edge("e-mix-train", "mix", "filt", "M 228 205 L 268 175 L 285 155", medium="supply", temp_role="mixed_air_temperature"),
        _edge("e-filt-dx", "filt", "dx", "M 345 155 H 420", medium="supply", temp_role="mixed_air_temperature"),
        _edge("e-dx-gas", "dx", "gas", "M 455 155 H 530", medium="supply", temp_role="discharge_air_temperature"),
        _edge("e-gas-fan", "gas", "fan", "M 565 155 H 650", medium="supply", temp_role="discharge_air_temperature"),
        _edge("e-fan-tee", "fan", "tee", "M 685 155 H 870", medium="supply", flow_role="discharge_air_volume_flow_rate", temp_role="discharge_air_temperature"),
        _edge("e-tee-drop", "tee", "tee", "M 870 175 L 870 310", medium="supply", flow_role="discharge_air_volume_flow_rate", temp_role="discharge_air_temperature"),
        _edge("e-trunk-main", "tee", "tee", f"M 120 {trunk_y} H 1060", medium="supply", flow_role="discharge_air_volume_flow_rate", temp_role="discharge_air_temperature"),
    ]
    for i, zone in enumerate(zones):
        short = _zone_label(zone)
        vx, vy = _vav_positions(len(zones))[i]
        vnid = f"vav-{zone}"
        rnid = f"rh-{zone}"
        nodes.append(
            _node(
                vnid,
                "vav",
                vx,
                vy,
                label=short,
                readouts=[
                    _read(f"discharge_air_volume_flow_rate@{zone}", "flow_m3s", "Q"),
                    _read(f"zone_air_temperature@{zone}", "temp_c", "ZT"),
                ],
            )
        )
        nodes.append(
            _node(
                rnid,
                "reheat",
                vx,
                vy + 95,
                label="RH",
                readouts=[_read(f"terminal_unit_heating_valve_position_command@{zone}", "percent", "VLV")],
            )
        )
        edges.append(
            _edge(
                f"e-trunk-{zone}",
                "tee",
                vnid,
                f"M {vx} {trunk_y} L {vx} {vy - 22}",
                medium="supply",
                flow_role=f"vav_flow:{zone}",
                temp_role="discharge_air_temperature",
            )
        )
        edges.append(
            _edge(f"e-{zone}-rh", vnid, rnid, f"M {vx} {vy + 20} L {vx} {vy + 72}", medium="branch", temp_role=f"zone_air_temperature@{zone}")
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
        "viewBox": "0 0 1120 660",
        "vav_zones": zones,
    }


def build_waterside_topology(bundle: dict[str, Any]) -> dict[str, Any]:
    pump = (bundle.get("curves", {}).get("pumps") or [{}])[0]
    zones = _vav_zones(bundle)
    hws_y = 175
    hwr_y = 485
    nodes = [
        _node(
            "boiler",
            "boiler",
            105,
            360,
            label="Boiler",
            readouts=[
                _read("boiler_operating_status", "status", "BLR"),
                _read("supply_hot_water_temperature", "temp_c", "HWS"),
            ],
        ),
        _node(
            "pump",
            "pump",
            105,
            465,
            label="HW pump",
            readouts=[
                _read("pump_command", "percent", "VFD"),
                _read("hw_loop_flow_m3s", "flow_ls", "Q"),
                _read("hw_differential_pressure_pa", "pressure_pa", "dP"),
            ],
        ),
        _node("sup_hdr", "header", 520, hws_y, label="HWS hdr", readouts=[_read("supply_hot_water_temperature", "temp_c", "T")]),
        _node("ret_hdr", "header", 520, hwr_y, label="HWR hdr", readouts=[_read("return_hot_water_temperature", "temp_c", "T")]),
        _node("dp", "sensor", 360, 330, label="DP", readouts=[_read("hw_differential_pressure_pa", "pressure_pa", "dP")]),
        _node("bypass", "valve", 1040, 330, label="Bypass", readouts=[_read("hw_bypass_valve_position", "percent", "BP")]),
    ]
    edges = [
        _edge("e-boi-pump", "boiler", "pump", "M 138 400 L 138 440", medium="hw_hot", flow_role="hw_loop_flow_m3s", temp_role="supply_hot_water_temperature"),
        _edge("e-pump-hws", "pump", "sup_hdr", "M 138 465 L 138 330 Q 220 175 300 175", medium="hw_hot", flow_role="hw_loop_flow_m3s", temp_role="supply_hot_water_temperature"),
        _edge("e-hws-main", "sup_hdr", "sup_hdr", "M 300 175 H 1020", medium="hw_hot", flow_role="hw_loop_flow_m3s", temp_role="supply_hot_water_temperature"),
        _edge("e-hwr-main", "ret_hdr", "ret_hdr", "M 300 485 H 1020", medium="hw_return", flow_role="hw_loop_flow_m3s", temp_role="return_hot_water_temperature"),
        _edge("e-ret-pump", "ret_hdr", "pump", "M 300 485 L 175 485 L 138 500", medium="hw_return", flow_role="hw_loop_flow_m3s", temp_role="return_hot_water_temperature"),
        _edge("e-dp-tie", "sup_hdr", "dp", "M 380 175 L 360 300", medium="hw", flow_role="hw_differential_pressure_pa"),
        _edge("e-bypass-sup", "sup_hdr", "bypass", "M 1020 175 L 1040 280", medium="bypass", flow_role="hw_bypass_valve_position"),
        _edge("e-bypass-ret", "bypass", "ret_hdr", "M 1040 380 L 1040 485", medium="bypass", flow_role="hw_bypass_valve_position"),
    ]
    for i, zone in enumerate(zones):
        vx, vy = _vav_positions(len(zones), x0=300, y1=330, y2=430, cols=6, gap=124)[i]
        short = _zone_label(zone)
        nid = f"rhv-{zone}"
        nodes.append(
            _node(
                nid,
                "valve_2way",
                vx,
                vy,
                label=f"RH {short}",
                readouts=[_read(f"terminal_unit_heating_valve_position_command@{zone}", "percent", "V")],
            )
        )
        edges.append(
            _edge(
                f"e-hws-{zone}",
                "sup_hdr",
                nid,
                f"M {vx} {hws_y} L {vx} {hws_y + 70} L {vx} 290",
                medium="hw_hot",
                flow_role="hw_loop_flow_m3s",
                temp_role="supply_hot_water_temperature",
            )
        )
        edges.append(
            _edge(f"e-ret-{zone}", nid, "ret_hdr", f"M {vx} 370 L {vx} {hwr_y - 20}", medium="hw_return", flow_role="hw_loop_flow_m3s")
        )
    design = float((pump.get("design") or {}).get("design_flow_m3s") or 0.0118)
    return {
        "domain": "waterside",
        "claim": bundle.get("claim"),
        "provenance": pump.get("provenance") or "EnergyPlus",
        "design": {"pump_m3s": design},
        "nodes": nodes,
        "edges": edges,
        "viewBox": "0 0 1120 660",
        "vav_zones": zones,
    }