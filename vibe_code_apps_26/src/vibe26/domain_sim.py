"""Separate airside and waterside simulation runtimes (shared EnergyPlus bundle)."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Literal

from .sim_engine import FAULT_CATALOG, SimRuntime
from .topology import build_airside_topology, build_waterside_topology

Domain = Literal["airside", "waterside"]

AIRSIDE_FAULTS = {
    "stuck_oa_damper",
    "leaking_cooling_valve",
    "failed_dat_sensor",
    "fan_vfd_fault",
    "vav_damper_stuck",
    "static_sensor_drift",
    "economizer_disabled",
    "filter_dp_high",
    "return_fan_trip",
    "oad_needs_cal",
    "mat_sensor_fail",
    "zone_sensor_bias",
    "simultaneous_heat_cool",
}

WATERSIDE_FAULTS = {
    "reheat_valve_stuck",
    "pump_vfd_fault",
    "hw_dp_sensor_drift",
    "bypass_stuck_closed",
    "boiler_fail_to_fire",
    "low_hw_flow",
    "isolation_valve_leak",
}

PUMP_VFD_FAULT = "pump_vfd_fault"


def _enrich_hw_points(p: dict[str, float], bundle: dict[str, Any], runtime: SimRuntime) -> dict[str, float]:
    out = dict(p)
    pump = (bundle.get("curves", {}).get("pumps") or [{}])[0]
    design = float((pump.get("design") or {}).get("design_flow_m3s") or 0.0118)
    cmd = float(out.get("chilled_water_pump_command") or out.get("pump_command") or 0.45)
    if PUMP_VFD_FAULT in runtime.faults:
        cmd *= 0.4
        out["pump_command"] = cmd
        out["chilled_water_pump_command"] = cmd
    rh_vals: list[float] = []
    for k, v in out.items():
        if "terminal_unit_heating_valve_position_command" in k:
            rh_vals.append(float(v))
    agg = sum(rh_vals) / len(rh_vals) if rh_vals else 35.0
    if "reheat_valve_stuck" in runtime.faults:
        agg = 95.0
    out["hw_reheat_valve_aggregate_pct"] = agg
    out["hw_loop_flow_m3s"] = design * cmd * (0.25 + 0.75 * (agg / 100.0))
    out["hw_differential_pressure_pa"] = 165_000 * cmd * (0.4 + 0.6 * (agg / 100.0))
    out["hw_bypass_valve_position"] = max(5.0, 100.0 - agg)
    out["hw_isolation_valve_position"] = 100.0
    out["hw_balance_valve_position"] = 72.0
    if "hw_dp_sensor_drift" in runtime.faults:
        out["hw_differential_pressure_pa_sensed"] = out["hw_differential_pressure_pa"] * 1.12
    else:
        out["hw_differential_pressure_pa_sensed"] = out["hw_differential_pressure_pa"]
    if "bypass_stuck_closed" in runtime.faults:
        out["hw_bypass_valve_position"] = 2.0
    if "boiler_fail_to_fire" in runtime.faults:
        out["boiler_operating_status"] = 0.0
        out["supply_hot_water_temperature"] = min(out.get("supply_hot_water_temperature") or 42.0, 44.0)
    if "low_hw_flow" in runtime.faults:
        out["hw_loop_flow_m3s"] *= 0.35
    return out


@dataclass
class DomainSimRuntime:
    domain: Domain
    bundle_path: str
    evidence_key: str = ""
    _core: SimRuntime = field(init=False, repr=False)
    functional_evidence: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        self._core = SimRuntime(bundle_path=self.bundle_path)
        self._core.load()
        if not self.evidence_key:
            self.evidence_key = f"functional_{self.domain}"

    def fault_catalog(self) -> dict[str, dict[str, str]]:
        allowed = AIRSIDE_FAULTS if self.domain == "airside" else WATERSIDE_FAULTS | {"reheat_valve_stuck"}
        return {k: v for k, v in FAULT_CATALOG.items() if k in allowed}

    def tick(self, steps: int = 1) -> None:
        self._core.tick(steps)

    def sync_from(self, other: "DomainSimRuntime") -> None:
        """Keep replay clock aligned."""
        self._core.idx = other._core.idx
        self._core.paused = other._core.paused
        self._core.speed = other._core.speed
        self._core.mode = other._core.mode
        self._core.units = other._core.units

    def control(self, **kwargs: Any) -> None:
        for k, v in kwargs.items():
            if v is None:
                continue
            if hasattr(self._core, k):
                setattr(self._core, k, v)

    def inject_fault(self, fault_id: str, active: bool) -> None:
        if fault_id not in self.fault_catalog():
            raise ValueError(fault_id)
        self._core.inject_fault(fault_id, active)

    def write_override(self, key: str, value: float) -> None:
        self._core.write_override(key, value)

    def state(self) -> dict[str, Any]:
        raw = self._core.state()
        pts = dict(raw["points"])
        bundle = self._core._bundle
        fan = (bundle.get("curves", {}).get("fans") or [{}])[0]
        pump = (bundle.get("curves", {}).get("pumps") or [{}])[0]
        if self.domain == "waterside":
            pts = _enrich_hw_points(pts, bundle, self._core)
            live_pump = self._core._live_pump_operating_point(pts, pump)
            if live_pump and live_pump.get("flow_m3s") is not None:
                pts["hw_loop_flow_m3s"] = float(live_pump["flow_m3s"])
            if live_pump and live_pump.get("head_pa") is not None:
                pts["hw_differential_pressure_pa"] = float(live_pump["head_pa"])
        elif self.domain == "airside":
            pts.setdefault("exhaust_air_damper_position", pts.get("outdoor_air_intake_damper_position", 0.0) * 0.85)
            pts.setdefault("return_air_damper_position", max(0.0, 100.0 - float(pts.get("outdoor_air_intake_damper_position") or 0.0)))

        topo = build_airside_topology(bundle) if self.domain == "airside" else build_waterside_topology(bundle)

        out = {
            "domain": self.domain,
            "clock": raw["clock"],
            "idx": raw["idx"],
            "interval_minutes": raw["interval_minutes"],
            "paused": raw["paused"],
            "speed": raw["speed"],
            "mode": raw["mode"],
            "units": raw["units"],
            "points": pts,
            "faults_active": sorted(self._core.faults & set(self.fault_catalog().keys())),
            "fault_catalog": self.fault_catalog(),
            "alarms": [a for a in raw["alarms"] if self._alarm_for_domain(str(a.get("id", "")))],
            "topology": topo,
            "claim": bundle.get("claim"),
            "provenance": topo.get("provenance"),
            "equipment_tree": raw.get("equipment_tree"),
            "site_meta": raw.get("site_meta"),
            "functional_tests": self.functional_evidence,
        }
        if self.domain == "airside":
            out["fan_curve"] = fan
            raw_fan = dict(raw)
            live_fan = self._core._live_fan_operating_point(pts, fan)
            if live_fan:
                raw_fan["fan_operating_point"] = live_fan
            fop = self._fan_op(pts, fan, raw_fan)
            if fop and fop.get("flow_m3s") is not None:
                pts["discharge_air_volume_flow_rate"] = float(fop["flow_m3s"])
            out["points"] = pts
            out["fan_operating_point"] = fop
            out["permissives"] = raw.get("permissives") or {}
        else:
            out["pump_curve"] = pump
            raw_pump = dict(raw)
            live_op = self._core._live_pump_operating_point(pts, pump)
            if live_op:
                raw_pump["pump_operating_point"] = live_op
            pop = self._pump_op(pts, pump, raw_pump)
            if pop and pop.get("flow_m3s") is not None:
                pts["hw_loop_flow_m3s"] = float(pop["flow_m3s"])
            if pop and pop.get("head_pa") is not None:
                pts["hw_differential_pressure_pa"] = float(pop["head_pa"])
            out["points"] = pts
            out["pump_operating_point"] = pop
        return out

    def _alarm_for_domain(self, aid: str) -> bool:
        if self.domain == "airside":
            return not aid.startswith("ALM-HW")
        return aid.startswith("ALM-HW") or "HW" in aid

    def _fan_op(self, pts: dict[str, float], fan: dict[str, Any], raw: dict[str, Any]) -> dict[str, float] | None:
        if self.functional_evidence:
            for key in ("max_cool", "recirc", "static_pressure_reset", "damper_stroke"):
                block = self.functional_evidence.get(key) or {}
                if block.get("fan_operating_point"):
                    return block["fan_operating_point"]
        return raw.get("fan_operating_point")

    def _pump_op(self, pts: dict[str, float], pump: dict[str, Any], raw: dict[str, Any]) -> dict[str, float] | None:
        if self.functional_evidence:
            for key in ("pump_curve_dp", "valve_stroke_max", "boiler_enable_reset", "min_flow_bypass"):
                block = self.functional_evidence.get(key) or {}
                if block.get("pump_operating_point"):
                    return block["pump_operating_point"]
        op = raw.get("pump_operating_point") or {}
        if op and pts.get("hw_differential_pressure_pa"):
            op = copy.deepcopy(op)
            op["hw_differential_pressure_pa"] = pts["hw_differential_pressure_pa"]
        return op


class LabTwin:
    """Paired airside + waterside labs sharing one bundle file."""

    def __init__(self, bundle_path: str) -> None:
        self.bundle_path = bundle_path
        self.air = DomainSimRuntime("airside", bundle_path)
        self.water = DomainSimRuntime("waterside", bundle_path)
        self.air._core.load()
        self.water._core.load()
        self.water.sync_from(self.air)

    def tick_both(self, steps: int = 1) -> None:
        self.air.tick(steps)
        self.water.sync_from(self.air)