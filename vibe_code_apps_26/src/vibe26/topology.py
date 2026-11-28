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
        _node("ea", "damper", 112, 95, label="EA", readouts=[_read("exhaust_air_damper_position", "percent", "EAD")]),
        _node("oa", "damper", 112, 195, label="OA", readouts=[_read("outdoor_air_intake_damper_position", "percent", "OAD")]),
        _node("ra", "damper", 112, 295, label="RA", readouts=[_read("return_air_damper_position", "percent", "RAD")]),
        _node("mix", "mixing_box", 252, 205, label="Mixing", readouts=[_read("mixed_air_temperature", "temp_c", "MAT")]),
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
        _node("static", "sensor", 718, 95, label="Duct SP", readouts=[_read("discharge_air_static_pressure", "pressure_pa", "SAP")]),
        _node("dat", "sensor", 718, 235, label="DAT", readouts=[_read("discharge_air_temperature", "temp_c", "DAT")]),
        _node("tee", "duct", 850, train_y, label="Trunk", readouts=[]),
    ]
    edges = [
        _edge("e-ea-mix", "ea", "mix", "M 138 95 L 185 150 L 230 190", medium="oa", flow_role="outdoor_air_intake_damper_position"),
        _edge("e-oa-mix", "oa", "mix", "M 138 195 L 210 195 L 235 200", medium="oa", flow_role="outdoor_air_intake_damper_position"),
        _edge("e-ra-mix", "ra", "mix", "M 138 295 L 185 240 L 230 215", medium="supply", flow_role="return_air_damper_position"),
        _edge("e-mix-train", "mix", "filt", "M 280 205 L 268 175 L 285 155", medium="supply", temp_role="mixed_air_temperature"),
        _edge("e-filt-dx", "filt", "dx", "M 345 155 H 420", medium="supply", temp_role="mixed_air_temperature"),
        _edge("e-dx-gas", "dx", "gas", "M 455 155 H 530", medium="supply", temp_role="discharge_air_temperature"),
        _edge("e-gas-fan", "gas", "fan", "M 565 155 H 650", medium="supply", temp_role="discharge_air_temperature"),
        _edge("e-fan-tee", "fan", "tee", "M 685 155 H 850", medium="supply", flow_role="discharge_air_volume_flow_rate", temp_role="discharge_air_temperature"),
        _edge("e-tee-drop", "tee", "tee", "M 850 175 L 850 310", medium="supply", flow_role="discharge_air_volume_flow_rate", temp_role="discharge_air_temperature"),
        _edge("e-trunk-main", "tee", "tee", f"M 120 {trunk_y} H 990", medium="supply", flow_role="discharge_air_volume_flow_rate", temp_role="discharge_air_temperature"),
    ]
    for i, zone in enumerate(zones):
        short = _zone_label(zone)
        vx, vy = _vav_positions(len(zones), x0=168, y1=388, y2=448, cols=5, gap=188)[i]
        rh_y = vy + 40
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
                rh_y,
                label="",
                readouts=[_read(f"terminal_unit_heating_valve_position_command@{zone}", "percent", "VLV")],
            )
        )
        edges.append(
            _edge(
                f"e-trunk-{zone}",
                "tee",
                rnid,
                f"M {vx} {trunk_y} L {vx} {vy - 20} L {vx} {rh_y + 24}",
                medium="supply",
                flow_role=f"vav_flow:{zone}",
                temp_role="discharge_air_temperature",
            )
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
        "viewBox": "40 0 1040 680",
        "vav_zones": zones,
    }


def build_waterside_topology(bundle: dict[str, Any]) -> dict[str, Any]:
    pump = (bundle.get("curves", {}).get("pumps") or [{}])[0]
    zones = _vav_zones(bundle)
    hws_y = 175
    hwr_y = 485
    boi_x = 228
    boi_y = 335
    pump_y = 455
    hdr_x = 540
    nodes = [
        _node(
            "boiler",
            "boiler",
            boi_x,
            boi_y,
            label="Boiler",
            readouts=[
                _read("boiler_operating_status", "status", "BLR"),
                _read("supply_hot_water_temperature", "temp_c", "HWS"),
            ],
        ),
        _node(
            "pump",
            "pump",
            boi_x,
            pump_y,
            label="HW pump",
            readouts=[
                _read("pump_command", "percent", "VFD"),
                _read("hw_loop_flow_m3s", "flow_ls", "Q"),
                _read("hw_differential_pressure_pa", "pressure_pa", "dP"),
            ],
        ),
        _node("sup_hdr", "header", hdr_x, hws_y, label="HWS hdr", readouts=[_read("supply_hot_water_temperature", "temp_c", "T")]),
        _node("ret_hdr", "header", hdr_x, hwr_y, label="HWR hdr", readouts=[_read("return_hot_water_temperature", "temp_c", "T")]),
        _node("dp", "sensor", 295, 248, label="DP", readouts=[_read("hw_differential_pressure_pa", "pressure_pa", "dP")]),
        _node("bypass", "valve", 862, 330, label="Bypass", readouts=[_read("hw_bypass_valve_position", "percent", "BP")]),
    ]
    hx0 = 340
    pipe_x = boi_x - 28
    edges = [
        _edge(
            "e-boi-pump",
            "boiler",
            "pump",
            f"M {pipe_x} {boi_y + 24} L {pipe_x} {pump_y - 28}",
            medium="hw_hot",
            flow_role="hw_loop_flow_m3s",
            temp_role="supply_hot_water_temperature",
        ),
        _edge(
            "e-pump-hws",
            "pump",
            "sup_hdr",
            f"M {boi_x + 32} {pump_y} L {hx0 - 20} {pump_y} L {hx0 - 20} {hws_y} L {hx0} {hws_y}",
            medium="hw_hot",
            flow_role="hw_loop_flow_m3s",
            temp_role="supply_hot_water_temperature",
        ),
        _edge("e-hws-main", "sup_hdr", "sup_hdr", f"M {hx0} {hws_y} H 850", medium="hw_hot", flow_role="hw_loop_flow_m3s", temp_role="supply_hot_water_temperature"),
        _edge("e-hwr-main", "ret_hdr", "ret_hdr", f"M {hx0} {hwr_y} H 850", medium="hw_return", flow_role="hw_loop_flow_m3s", temp_role="return_hot_water_temperature"),
        _edge(
            "e-ret-pump",
            "ret_hdr",
            "pump",
            f"M {hx0} {hwr_y} L {boi_x - 20} {hwr_y} L {boi_x - 20} {pump_y + 8} L {boi_x - 12} {pump_y + 12}",
            medium="hw_return",
            flow_role="hw_loop_flow_m3s",
            temp_role="return_hot_water_temperature",
        ),
        _edge("e-dp-tie", "sup_hdr", "dp", f"M {hx0 + 40} {hws_y + 40} L 295 268", medium="hw", flow_role="hw_differential_pressure_pa"),
        _edge(
            "e-bypass-loop",
            "sup_hdr",
            "ret_hdr",
            f"M 846 {hws_y} L 862 {hws_y} L 862 {hwr_y} L 846 {hwr_y}",
            medium="bypass",
            flow_role="hw_bypass_valve_position",
            temp_role="supply_hot_water_temperature",
        ),
    ]
    for i, zone in enumerate(zones):
        vx, vy = _vav_positions(len(zones), x0=390, y1=310, y2=398, cols=5, gap=118)[i]
        short = _zone_label(zone)
        vnid = f"rhv-{zone}"
        cnid = f"rhcoil-{zone}"
        coil_y = vy + 34
        nodes.append(
            _node(
                vnid,
                "valve_2way",
                vx,
                vy,
                label=f"RH {short}",
                readouts=[_read(f"terminal_unit_heating_valve_position_command@{zone}", "percent", "V")],
            )
        )
        nodes.append(_node(cnid, "reheat", vx, coil_y, label="", readouts=[]))
        edges.append(
            _edge(
                f"e-sup-{zone}",
                "sup_hdr",
                cnid,
                f"M {vx} {hws_y} L {vx} {coil_y}",
                medium="hw_hot",
                flow_role="hw_loop_flow_m3s",
                temp_role="supply_hot_water_temperature",
            )
        )
        edges.append(
            _edge(
                f"e-ret-{zone}",
                cnid,
                "ret_hdr",
                f"M {vx} {coil_y} L {vx} {hwr_y}",
                medium="hw_return",
                flow_role="hw_loop_flow_m3s",
                temp_role="return_hot_water_temperature",
            )
        )
    design = float((pump.get("design") or {}).get("design_flow_m3s") or 0.0118)
    return {
        "domain": "waterside",
        "claim": bundle.get("claim"),
        "provenance": pump.get("provenance") or "EnergyPlus",
        "design": {"pump_m3s": design},
        "nodes": nodes,
        "edges": edges,
        "viewBox": "40 0 1040 680",
        "vav_zones": zones,
    }