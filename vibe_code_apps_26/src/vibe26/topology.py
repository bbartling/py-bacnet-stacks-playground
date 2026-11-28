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


def _node(nid: str, kind: str, x: float, y: float, *, label: str = "", roles: list[str] | None = None) -> dict[str, Any]:
    return {
        "id": nid,
        "kind": kind,
        "label": label or nid,
        "x": x,
        "y": y,
        "roles": roles or [],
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
        _node("oa", "damper", 40, 200, label="OA", roles=["outdoor_air_intake_damper_position"]),
        _node("ra", "damper", 40, 280, label="RA", roles=["return_air_damper_position"]),
        _node("ea", "damper", 40, 120, label="EA", roles=["exhaust_air_damper_position"]),
        _node("mix", "mixing_box", 160, 240, label="Mixing", roles=["mixed_air_temperature"]),
        _node("filt", "filter", 250, 240, label="Filter", roles=[]),
        _node("dx", "coil_cool", 330, 240, label="DX", roles=["cooling_coil_command"]),
        _node("gas", "coil_heat", 410, 240, label="Gas", roles=["heating_coil_command"]),
        _node("fan", "fan", 520, 240, label="Supply fan", roles=["supply_fan_command", "discharge_air_volume_flow_rate"]),
        _node("static", "sensor", 620, 200, label="Duct SP", roles=["discharge_air_static_pressure"]),
        _node("dat", "sensor", 620, 280, label="DAT", roles=["discharge_air_temperature"]),
        _node("trunk", "duct", 700, 240, label="Supply trunk", roles=["discharge_air_volume_flow_rate"]),
    ]
    edges = [
        _edge("e-oa-mix", "oa", "mix", "M 80 200 L 140 220 L 160 240", medium="oa", flow_role="outdoor_air_intake_damper_position"),
        _edge("e-ra-mix", "ra", "mix", "M 80 280 L 140 260 L 160 250", medium="return", flow_role="return_air_damper_position"),
        _edge("e-mix-filt", "mix", "filt", "M 200 240 H 250", medium="supply", temp_role="mixed_air_temperature"),
        _edge("e-filt-dx", "filt", "dx", "M 300 240 H 330", medium="supply", temp_role="mixed_air_temperature"),
        _edge("e-dx-gas", "dx", "gas", "M 380 240 H 410", medium="supply", temp_role="discharge_air_temperature"),
        _edge("e-gas-fan", "gas", "fan", "M 460 240 H 520", medium="supply", temp_role="discharge_air_temperature"),
        _edge("e-fan-trunk", "fan", "trunk", "M 560 240 H 700", medium="supply", flow_role="discharge_air_volume_flow_rate", temp_role="discharge_air_temperature"),
    ]
    x0 = 760
    branch_w = max(70, min(95, 520 // max(len(zones), 1)))
    for i, zone in enumerate(zones):
        vx = x0 + i * branch_w
        nid = f"vav-{zone}"
        nodes.append(
            _node(nid, "vav", vx, 240, label=zone, roles=[f"discharge_air_volume_flow_rate@{zone}", f"zone_air_temperature@{zone}"])
        )
        nodes.append(_node(f"rh-{zone}", "reheat", vx, 320, label="RH", roles=[f"terminal_unit_heating_valve_position_command@{zone}"]))
        edges.append(
            _edge(
                f"e-trunk-{zone}",
                "trunk",
                nid,
                f"M 720 240 H {vx - 20} Q {vx} 240 {vx} 260",
                medium="supply",
                flow_role=f"vav_flow:{zone}",
                temp_role="discharge_air_temperature",
            )
        )
        edges.append(
            _edge(
                f"e-{zone}-rh",
                nid,
                f"rh-{zone}",
                f"M {vx} 270 L {vx} 310",
                medium="branch",
                temp_role=f"zone_air_temperature@{zone}",
            )
        )
    prov = fan.get("provenance") or fan.get("source") or "EnergyPlus"
    return {
        "domain": "airside",
        "claim": bundle.get("claim"),
        "provenance": prov,
        "design_flow_m3s": (fan.get("design") or {}).get("design_flow_m3s"),
        "nodes": nodes,
        "edges": edges,
        "viewBox": "0 0 980 420",
        "vav_zones": zones,
    }


def build_waterside_topology(bundle: dict[str, Any]) -> dict[str, Any]:
    pump = (bundle.get("curves", {}).get("pumps") or [{}])[0]
    zones = _vav_zones(bundle)
    nodes = [
        _node("boiler", "boiler", 80, 220, label="HW boiler", roles=["boiler_operating_status", "supply_hot_water_temperature"]),
        _node("pump", "pump", 220, 220, label="HW pump VFD", roles=["pump_command", "hw_loop_flow_m3s"]),
        _node("sup_hdr", "header", 360, 200, label="Supply header", roles=["supply_hot_water_temperature"]),
        _node("ret_hdr", "header", 360, 280, label="Return header", roles=["return_hot_water_temperature"]),
        _node("iso", "valve", 300, 200, label="Isolation", roles=["hw_isolation_valve_position"]),
        _node("bal", "valve", 300, 280, label="Balance", roles=["hw_balance_valve_position"]),
        _node("dp", "sensor", 440, 240, label="DP", roles=["hw_differential_pressure_pa"]),
        _node("bypass", "valve", 500, 300, label="Bypass", roles=["hw_bypass_valve_position"]),
    ]
    edges = [
        _edge("e-boi-pump", "boiler", "pump", "M 120 220 H 200", medium="hw_hot", flow_role="hw_loop_flow_m3s", temp_role="supply_hot_water_temperature"),
        _edge("e-pump-sup", "pump", "sup_hdr", "M 250 220 H 360", medium="hw_hot", flow_role="hw_loop_flow_m3s", temp_role="supply_hot_water_temperature"),
        _edge("e-ret-pump", "ret_hdr", "pump", "M 360 280 H 250 L 220 250", medium="hw_return", flow_role="hw_loop_flow_m3s", temp_role="return_hot_water_temperature"),
        _edge("e-sup-iso", "sup_hdr", "iso", "M 390 200 H 300", medium="hw_hot", flow_role="hw_loop_flow_m3s"),
        _edge("e-ret-bal", "ret_hdr", "bal", "M 390 280 H 300", medium="hw_return", flow_role="hw_loop_flow_m3s"),
        _edge("e-dp-bridge", "sup_hdr", "dp", "M 400 210 L 440 230", medium="hw", flow_role="hw_differential_pressure_pa"),
        _edge("e-bypass-loop", "sup_hdr", "bypass", "M 420 200 Q 460 250 500 290", medium="bypass", flow_role="hw_bypass_valve_position"),
        _edge("e-bypass-ret", "bypass", "ret_hdr", "M 500 310 L 420 290", medium="bypass", flow_role="hw_bypass_valve_position"),
    ]
    x0 = 560
    branch_w = max(70, min(90, 400 // max(len(zones), 1)))
    for i, zone in enumerate(zones):
        vx = x0 + i * branch_w
        nid = f"rhv-{zone}"
        nodes.append(_node(nid, "valve_2way", vx, 200, label=f"RH {zone}", roles=[f"terminal_unit_heating_valve_position_command@{zone}"]))
        edges.append(
            _edge(
                f"e-sup-{zone}",
                "sup_hdr",
                nid,
                f"M 400 200 H {vx - 15} Q {vx} 200 {vx} 210",
                medium="hw_hot",
                flow_role="hw_loop_flow_m3s",
                temp_role="supply_hot_water_temperature",
            )
        )
        edges.append(
            _edge(
                f"e-{zone}-ret",
                nid,
                "ret_hdr",
                f"M {vx} 230 L {vx} 270",
                medium="hw_return",
                flow_role="hw_loop_flow_m3s",
                temp_role="return_hot_water_temperature",
            )
        )
    prov = pump.get("provenance") or "EnergyPlus"
    return {
        "domain": "waterside",
        "claim": bundle.get("claim"),
        "provenance": prov,
        "design_flow_m3s": (pump.get("design") or {}).get("design_flow_m3s"),
        "nodes": nodes,
        "edges": edges,
        "viewBox": "0 0 980 420",
        "vav_zones": zones,
    }