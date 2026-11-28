"""Data-model-driven duct and piping graphs for schematic rendering."""

from __future__ import annotations

from typing import Any

from .functional_tests import NON_WRITABLE_VAV_ZONES, WRITABLE_VAV_ZONES
from .pipe_paths import G, orth, snap


def _vav_zones(bundle: dict[str, Any]) -> list[str]:
    if "vav_zones" in bundle:
        return list(bundle["vav_zones"])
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
    label: str | None = None,
    readouts: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    return {
        "id": nid,
        "kind": kind,
        "label": nid if label is None else label,
        "x": snap(x),
        "y": snap(y),
        "readouts": readouts or [],
    }


def _edge(
    eid: str,
    from_id: str,
    to_id: str,
    path: str,
    *,
    medium: str,
    flow_role: str = "",
    temp_role: str = "",
    conveyance: str = "duct",
    tap: bool = False,
) -> dict[str, Any]:
    return {
        "id": eid,
        "from": from_id,
        "to": to_id,
        "path": path,
        "medium": medium,
        "flow_role": flow_role,
        "temp_role": temp_role,
        "conveyance": conveyance,
        "tap": tap,
    }


def _zone_label(zone: str) -> str:
    return zone.replace("SPACE", "S").replace("-1", "")


def _vav_positions(n: int, *, x0: float = 168, y1: float = 392, y2: float = 448, cols: int = 5, gap: float = 184) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    gap = snap(gap)
    x0 = snap(x0)
    for i in range(n):
        row = 0 if i < cols else 1
        col = i if i < cols else i - cols
        x = snap(x0 + col * gap)
        y = snap(y1 if row == 0 else y2)
        out.append((x, y))
    return out


def build_airside_topology(bundle: dict[str, Any]) -> dict[str, Any]:
    fan = (bundle.get("curves", {}).get("fans") or [{}])[0]
    zones = _vav_zones(bundle)
    native = bundle.get("timeseries", {}).get("source", {}).get("kind") == "energyplus_native_minute"
    train_y = snap(152)
    trunk_y = snap(304)
    mix_x, mix_y = snap(256), snap(192)
    duct_bus_x = snap(208)
    damper_x = snap(112)
    nodes = [
        _node("ea", "damper", damper_x, snap(88), label="EA", readouts=[_read("exhaust_air_damper_position", "percent", "EAD")]),
        _node("oa", "damper", damper_x, snap(176), label="OA", readouts=[_read("outdoor_air_intake_damper_position", "percent", "OAD")]),
        _node("ra", "damper", damper_x, snap(264), label="RA", readouts=[_read("return_air_damper_position", "percent", "RAD")]),
        _node("mix", "mixing_box", mix_x, mix_y, label="Mixing", readouts=[_read("mixed_air_temperature", "temp_c", "MAT")]),
        _node("filt", "filter", snap(320), train_y, label="Filter", readouts=[]),
        _node("dx", "coil_cool", snap(416), train_y, label="CHW coil" if native else "DX coil", readouts=[_read("cooling_coil_command", "percent", "CC")]),
        _node("gas", "coil_heat", snap(520), train_y, label="HW coil" if native else "Gas heat", readouts=[_read("heating_coil_command", "percent", "HC")]),
        _node(
            "fan",
            "fan",
            snap(640),
            train_y,
            label="Supply fan",
            readouts=[
                _read("supply_fan_command", "percent", "VFD"),
                _read("discharge_air_volume_flow_rate", "flow_m3s", "Q"),
            ],
        ),
        _node("static", "sensor", snap(736), snap(88), label="Duct SP", readouts=[_read("discharge_air_static_pressure", "pressure_pa", "SAP")]),
        _node("dat", "sensor", snap(736), snap(232), label="DAT", readouts=[_read("discharge_air_temperature", "temp_c", "DAT")]),
        _node("tee", "duct", snap(840), train_y, label="Trunk", readouts=[]),
    ]
    port_e = damper_x + 24
    port_mix_w = mix_x - 24
    edges = [
        _edge("e-ea-mix", "ea", "mix", orth((port_e, 88), (duct_bus_x, 88), (duct_bus_x, mix_y), (port_mix_w, mix_y)), medium="oa", flow_role="outdoor_air_intake_damper_position", conveyance="duct"),
        _edge("e-oa-mix", "oa", "mix", orth((port_e, 176), (duct_bus_x, 176), (duct_bus_x, mix_y), (port_mix_w, mix_y)), medium="oa", flow_role="outdoor_air_intake_damper_position", conveyance="duct"),
        _edge("e-ra-mix", "ra", "mix", orth((port_e, 264), (duct_bus_x, 264), (duct_bus_x, mix_y + 16), (port_mix_w, mix_y + 16), (port_mix_w, mix_y)), medium="return", flow_role="return_air_damper_position", conveyance="duct"),
        _edge("e-mix-filt", "mix", "filt", orth((mix_x + 24, mix_y), (mix_x + 24, train_y), (snap(320) - 28, train_y)), medium="supply", temp_role="mixed_air_temperature", conveyance="duct"),
        _edge("e-filt-dx", "filt", "dx", orth((snap(320) + 28, train_y), (snap(416) - 28, train_y)), medium="supply", temp_role="mixed_air_temperature", conveyance="duct"),
        _edge("e-dx-gas", "dx", "gas", orth((snap(416) + 28, train_y), (snap(520) - 28, train_y)), medium="supply", temp_role="discharge_air_temperature", conveyance="duct"),
        _edge("e-gas-fan", "gas", "fan", orth((snap(520) + 28, train_y), (snap(640) - 36, train_y)), medium="supply", temp_role="discharge_air_temperature", conveyance="duct"),
        _edge("e-fan-tee", "fan", "tee", orth((snap(640) + 36, train_y), (snap(840) - 20, train_y)), medium="supply", flow_role="discharge_air_volume_flow_rate", temp_role="discharge_air_temperature", conveyance="duct"),
        _edge("e-static-tap", "tee", "static", orth((736, train_y), (736, 104)), medium="supply", tap=True),
        _edge("e-dat-tap", "tee", "dat", orth((736, train_y), (736, 216)), medium="supply", tap=True),
        _edge("e-tee-drop", "tee", "tee", orth((snap(840), train_y + 20), (snap(840), trunk_y)), medium="supply", flow_role="discharge_air_volume_flow_rate", temp_role="discharge_air_temperature", conveyance="duct"),
        _edge("e-trunk-main", "tee", "tee", orth((snap(152), trunk_y), (snap(976), trunk_y)), medium="supply", flow_role="discharge_air_volume_flow_rate", temp_role="discharge_air_temperature", conveyance="duct"),
    ]
    for i, zone in enumerate(zones):
        short = _zone_label(zone)
        vx, vy = _vav_positions(len(zones), gap=176)[i]
        rh_y = snap(vy + 40)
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
                orth((vx, trunk_y), (vx, vy - 20), (vx, rh_y + 24)),
                medium="supply",
                flow_role=f"vav_flow:{zone}",
                temp_role="discharge_air_temperature",
                conveyance="duct",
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
        "viewBox": "32 32 1008 608",
        "grid": G,
        "vav_zones": zones,
    }


def build_waterside_topology(bundle: dict[str, Any]) -> dict[str, Any]:
    pump = (bundle.get("curves", {}).get("pumps") or [{}])[0]
    zones = _vav_zones(bundle)
    hws_y = snap(168)
    hwr_y = snap(480)
    boi_x = snap(232)
    boi_y = snap(328)
    pump_y = snap(448)
    hdr_x = snap(544)
    hx0 = snap(336)
    pipe_x = snap(boi_x - 32)
    branch_x0 = snap(392)
    branch_gap = 120
    dp_x = snap(hdr_x)
    dp_y = snap((hws_y + hwr_y) / 2)
    n_row = min(len(zones), 5)
    last_vx = branch_x0 + (n_row - 1) * branch_gap if n_row else branch_x0
    hdr_r = snap(last_vx + 24)
    byp_x = snap(hdr_r + 104)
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
        _node("dp", "sensor", dp_x, dp_y, label="DP", readouts=[_read("hw_differential_pressure_pa", "pressure_pa", "dP")]),
    ]
    edges = [
        _edge(
            "e-boi-pump",
            "boiler",
            "pump",
            orth((pipe_x, boi_y + 24), (pipe_x, pump_y - 28)),
            medium="hw_hot",
            flow_role="hw_loop_flow_m3s",
            temp_role="supply_hot_water_temperature",
            conveyance="pipe",
        ),
        _edge(
            "e-pump-hws",
            "pump",
            "sup_hdr",
            orth((boi_x + 32, pump_y), (hx0, pump_y), (hx0, hws_y)),
            medium="hw_hot",
            flow_role="hw_loop_flow_m3s",
            temp_role="supply_hot_water_temperature",
            conveyance="pipe",
        ),
        _edge("e-hws-main", "sup_hdr", "sup_hdr", orth((hx0, hws_y), (hdr_r, hws_y)), medium="hw_hot", flow_role="hw_loop_flow_m3s", temp_role="supply_hot_water_temperature", conveyance="pipe"),
        _edge("e-hwr-main", "ret_hdr", "ret_hdr", orth((hx0, hwr_y), (hdr_r, hwr_y)), medium="hw_return", flow_role="hw_loop_flow_m3s", temp_role="return_hot_water_temperature", conveyance="pipe"),
        _edge(
            "e-ret-pump",
            "ret_hdr",
            "pump",
            orth((hx0, hwr_y), (pipe_x, hwr_y), (pipe_x, pump_y + 24)),
            medium="hw_return",
            flow_role="hw_loop_flow_m3s",
            temp_role="return_hot_water_temperature",
            conveyance="pipe",
        ),
        _edge(
            "e-dp-hws",
            "sup_hdr",
            "dp",
            orth((dp_x, hws_y), (dp_x, dp_y - 22)),
            medium="hw_hot",
            flow_role="hw_differential_pressure_pa",
            conveyance="pipe",
            tap=True,
        ),
        _edge(
            "e-dp-hwr",
            "dp",
            "ret_hdr",
            orth((dp_x, dp_y + 22), (dp_x, hwr_y)),
            medium="hw_return",
            flow_role="hw_differential_pressure_pa",
            conveyance="pipe",
            tap=True,
        ),
    ]
    nodes.append(
        _node("bypass", "valve", byp_x, dp_y, label="Bypass", readouts=[_read("hw_bypass_valve_position", "percent", "BP")]),
    )
    edges.append(
        _edge(
            "e-bypass-loop",
            "sup_hdr",
            "ret_hdr",
            orth((hdr_r, hws_y), (byp_x, hws_y), (byp_x, hwr_y), (hdr_r, hwr_y)),
            medium="bypass",
            flow_role="hw_bypass_valve_position",
            temp_role="supply_hot_water_temperature",
            conveyance="pipe",
        )
    )
    for i, zone in enumerate(zones):
        vx, vy = _vav_positions(len(zones), x0=branch_x0, y1=snap(304), y2=snap(392), cols=5, gap=branch_gap)[i]
        vnid = f"rhv-{zone}"
        cnid = f"rhcoil-{zone}"
        coil_y = snap(vy + 32)
        nodes.append(
            _node(
                vnid,
                "valve_2way",
                vx,
                vy,
                label=f"RH-{i + 1}",
                readouts=[],
            )
        )
        nodes.append(
            _node(
                cnid,
                "reheat",
                vx,
                coil_y,
                label="",
                readouts=[_read(f"terminal_unit_heating_valve_position_command@{zone}", "percent", "V")],
            )
        )
        edges.append(
            _edge(
                f"e-sup-{zone}",
                "sup_hdr",
                cnid,
                orth((vx, hws_y), (vx, coil_y - 16)),
                medium="hw_hot",
                flow_role="hw_loop_flow_m3s",
                temp_role="supply_hot_water_temperature",
                conveyance="pipe",
            )
        )
        edges.append(
            _edge(
                f"e-ret-{zone}",
                cnid,
                "ret_hdr",
                orth((vx, coil_y + 16), (vx, hwr_y)),
                medium="hw_return",
                flow_role="hw_loop_flow_m3s",
                temp_role="return_hot_water_temperature",
                conveyance="pipe",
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
        "viewBox": "32 32 1040 608",
        "grid": G,
        "vav_zones": zones,
    }