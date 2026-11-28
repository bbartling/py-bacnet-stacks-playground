"""Lightweight replay plant with fault injection and alarms."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .export_lab import load_lab_bundle
from .role_keys import point_key, zone_legacy_key
from .sizing import operating_point_from_curves

DEFAULT_ZONE_MODULATORS: dict[str, dict[str, float]] = {
    "SPACE1-1": {"flow_scale": 1.22, "temp_bias_c": 0.38, "phase": 0.05},
    "SPACE2-1": {"flow_scale": 0.86, "temp_bias_c": 0.14, "phase": 0.41},
    "SPACE3-1": {"flow_scale": 1.04, "temp_bias_c": -0.08, "phase": 0.72},
    "SPACE4-1": {"flow_scale": 0.74, "temp_bias_c": -0.05, "phase": 0.19},
    "SPACE5-1": {"flow_scale": 0.95, "temp_bias_c": 0.22, "phase": 0.88},
}

FAULT_CATALOG: dict[str, dict[str, str]] = {
    "stuck_oa_damper": {"title": "Stuck OA damper (40% open)", "severity": "major"},
    "leaking_cooling_valve": {"title": "Leaking cooling valve", "severity": "major"},
    "failed_dat_sensor": {"title": "Failed DAT sensor (+4 °C bias)", "severity": "warning"},
    "fan_vfd_fault": {"title": "Supply fan VFD fault (45% flow)", "severity": "critical"},
    "vav_damper_stuck": {"title": "VAV damper stuck minimum", "severity": "major"},
    "reheat_valve_stuck": {"title": "Reheat valve stuck open", "severity": "major"},
    "static_sensor_drift": {"title": "Static pressure sensor drift", "severity": "warning"},
    "economizer_disabled": {"title": "Economizer logic disabled", "severity": "minor"},
    "filter_dp_high": {"title": "Filter high differential", "severity": "warning"},
    "return_fan_trip": {"title": "Return fan trip", "severity": "critical"},
    "oad_needs_cal": {"title": "OA damper calibration offset", "severity": "minor"},
    "mat_sensor_fail": {"title": "MAT sensor failed", "severity": "warning"},
    "zone_sensor_bias": {"title": "Zone temp sensor +2 °C bias", "severity": "warning"},
    "simultaneous_heat_cool": {"title": "Simultaneous reheat + cold deck", "severity": "major"},
    "pump_vfd_fault": {"title": "HW pump VFD fault (40% speed)", "severity": "critical"},
    "hw_dp_sensor_drift": {"title": "HW DP sensor drift (+12%)", "severity": "warning"},
    "bypass_stuck_closed": {"title": "HW bypass valve stuck closed", "severity": "major"},
    "boiler_fail_to_fire": {"title": "Boiler fail to ignite", "severity": "critical"},
    "low_hw_flow": {"title": "Low HW loop flow", "severity": "major"},
    "isolation_valve_leak": {"title": "Isolation valve passing", "severity": "minor"},
}


@dataclass
class SimRuntime:
    bundle_path: str
    idx: int = 0
    paused: bool = False
    speed: float = 1.0
    mode: str = "auto"
    lab_mode: str = "guided"
    role: str = "operator"
    units: str = "si"
    faults: set[str] = field(default_factory=set)
    alarms: list[dict[str, Any]] = field(default_factory=list)
    acked: set[str] = field(default_factory=set)
    resets: set[str] = field(default_factory=set)
    overrides: dict[str, float] = field(default_factory=dict)
    undo_stack: list[dict[str, float]] = field(default_factory=list)
    session_log: list[dict[str, Any]] = field(default_factory=list)
    functional_evidence: dict[str, Any] | None = None
    _bundle: dict[str, Any] = field(default_factory=dict, repr=False)

    def load(self) -> None:
        if self.bundle_path:
            self._bundle = load_lab_bundle(Path(self.bundle_path))
        else:
            self._bundle = load_lab_bundle()

    def interval_minutes(self) -> int:
        ts = self._bundle.get("timeseries") or {}
        return int(ts.get("interval_minutes") or 1)

    def horizon(self) -> int:
        for s in self._bundle.get("timeseries", {}).get("series", []):
            vals = s.get("values") or []
            if vals:
                return len(vals)
        return 1440

    def _series(self, role: str, energyplus_zone: str = "") -> list[float]:
        for s in self._bundle.get("timeseries", {}).get("series", []):
            if s.get("role") != role or s.get("terminal_id"):
                continue
            zone = str(s.get("energyplus_zone") or "")
            if energyplus_zone and zone != energyplus_zone:
                continue
            if not energyplus_zone and zone:
                continue
            return list(s.get("values") or [])
        for s in self._bundle.get("timeseries", {}).get("series", []):
            if s.get("role") == role and not s.get("terminal_id"):
                return list(s.get("values") or [])
        return []

    def _base(self, role: str, energyplus_zone: str = "") -> float | None:
        vals = self._series(role, energyplus_zone)
        if not vals:
            return None
        return float(vals[self.idx % len(vals)])

    def points_by_role(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for s in self._bundle.get("timeseries", {}).get("series", []):
            role = str(s.get("role"))
            zone = str(s.get("energyplus_zone") or "")
            vals = s.get("values") or []
            if not vals:
                continue
            if s.get("terminal_id"):
                out[f"{role}@{s['terminal_id']}"] = float(vals[self.idx % len(vals)])
                continue
            key = point_key(role, zone or None)
            out[key] = float(vals[self.idx % len(vals)])
            if zone and role == "zone_air_temperature":
                out[zone_legacy_key(zone)] = out[key]
            if zone and role == "discharge_air_volume_flow_rate":
                out[f"vav_flow:{zone}"] = out[key]

        if self._bundle.get("timeseries", {}).get("source", {}).get("kind") != "energyplus_native_minute":
            self._apply_zone_modulators(out)
        self._fill_missing_zone_points(out)

        oa = out.get("outdoor_air_intake_temperature", 10.0)
        ra = out.get("return_air_temperature") or (oa + 11.0)
        out.setdefault("return_air_temperature", ra)
        out.setdefault("mixed_air_temperature", 0.35 * oa + 0.65 * ra)
        out.setdefault("occupancy_status", 1.0)
        pump = (self._bundle.get("curves", {}).get("pumps") or [{}])[0]
        p_cmd = 0.45
        if self.functional_evidence:
            mc = self.functional_evidence.get("max_cool") or {}
            rec = self.functional_evidence.get("recirc") or {}
            src = mc if mc.get("passed") else rec
            pop = (src or {}).get("pump_operating_point") or {}
            p_cmd = float(pop.get("pump_command") or p_cmd)
        out.setdefault("pump_command", p_cmd)
        out.setdefault("chilled_water_pump_command", p_cmd)
        out.setdefault("boiler_operating_status", 1.0 if p_cmd > 0.1 else 0.0)
        out.setdefault("return_hot_water_temperature", 49.0)
        out.setdefault("supply_hot_water_temperature", 54.0)
        out.setdefault("hw_loop_flow_m3s", float(pump.get("design", {}).get("design_flow_m3s") or 0.0118) * p_cmd)
        return self._apply_faults(out)

    def _fill_missing_zone_points(self, out: dict[str, float]) -> None:
        trunk_flow = float(out.get("discharge_air_volume_flow_rate") or 0.35)
        zones = self._bundle.get("vav_zones", DEFAULT_ZONE_MODULATORS)
        for zone in zones:
            meta = DEFAULT_ZONE_MODULATORS.get(zone, {})
            flow_key = point_key("discharge_air_volume_flow_rate", zone)
            if flow_key not in out:
                scale = float(meta.get("flow_scale", 1.0))
                val = trunk_flow * 0.14 * scale
                out[flow_key] = val
                out[f"vav_flow:{zone}"] = val
            temp_key = point_key("zone_air_temperature", zone)
            if temp_key not in out:
                out[temp_key] = 22.0 + float(meta.get("temp_bias_c", 0.0))
                out[zone_legacy_key(zone)] = out[temp_key]
            valve_key = point_key("terminal_unit_heating_valve_position_command", zone)
            if valve_key not in out:
                out[valve_key] = 8.0 if zone != "SPACE5-1" else 0.0

    def _apply_zone_modulators(self, out: dict[str, float]) -> None:
        import math

        mods = self._bundle.get("zone_modulators") or DEFAULT_ZONE_MODULATORS
        for zone, meta in mods.items():
            flow_key = point_key("discharge_air_volume_flow_rate", zone)
            if flow_key in out:
                scale = float(meta.get("flow_scale", 1.0))
                phase = float(meta.get("phase", 0.0))
                wobble = 1.0 + 0.06 * math.sin(2.0 * math.pi * ((self.idx % 180) / 180.0 + phase))
                scaled = out[flow_key] * scale * wobble
                out[flow_key] = scaled
                out[f"vav_flow:{zone}"] = scaled
            temp_key = point_key("zone_air_temperature", zone)
            if temp_key in out and "temp_bias_c" in meta:
                biased = out[temp_key] + float(meta["temp_bias_c"])
                out[temp_key] = biased
                out[zone_legacy_key(zone)] = biased

    def _live_fan_operating_point(self, pts: dict[str, float], fan: dict[str, Any]) -> dict[str, float] | None:
        speed = float(pts.get("supply_fan_command") or 0.85)
        op = operating_point_from_curves(
            fan.get("flow_vs_pressure") or [],
            fan.get("system_curve") or [],
            y_key="pressure_pa",
            speed_ratio=speed,
        )
        if op:
            op["supply_fan_command"] = speed
        return op

    def _live_pump_operating_point(self, pts: dict[str, float], pump: dict[str, Any]) -> dict[str, float] | None:
        cmd = float(pts.get("chilled_water_pump_command") or pts.get("pump_command") or 0.5)
        op = operating_point_from_curves(
            pump.get("flow_vs_head") or [],
            pump.get("system_curve") or [],
            y_key="head_pa",
            speed_ratio=cmd,
        )
        if op:
            op["pump_command"] = cmd
        return op

    def _apply_faults(self, pts: dict[str, float]) -> dict[str, float]:
        p = dict(pts)
        if "stuck_oa_damper" in self.faults:
            p["outdoor_air_intake_damper_position"] = min(p.get("outdoor_air_intake_damper_position") or 40.0, 12.0)
            p["mixed_air_temperature"] = (p.get("mixed_air_temperature") or 20) + 2.5
        if "leaking_cooling_valve" in self.faults:
            sp = p.get("discharge_air_temperature_setpoint") or 12.8
            p["discharge_air_temperature"] = max(p.get("discharge_air_temperature") or sp, sp + 2.2)
        if "failed_dat_sensor" in self.faults:
            p["discharge_air_temperature_sensed"] = (p.get("discharge_air_temperature") or 13) + 4.0
        else:
            p["discharge_air_temperature_sensed"] = p.get("discharge_air_temperature")
        if "fan_vfd_fault" in self.faults:
            p["discharge_air_volume_flow_rate"] = (p.get("discharge_air_volume_flow_rate") or 2.4) * 0.45
            p["supply_fan_command"] = (p.get("supply_fan_command") or 0.85) * 0.45
            p["discharge_air_static_pressure"] = (p.get("discharge_air_static_pressure") or 800) * 0.55
        if "pump_vfd_fault" in self.faults:
            p["pump_command"] = (p.get("pump_command") or 0.5) * 0.4
            p["chilled_water_pump_command"] = p["pump_command"]
        if "vav_damper_stuck" in self.faults:
            for k in list(p.keys()):
                if k.startswith("discharge_air_volume_flow_rate@") or k.startswith("vav_flow:"):
                    p[k] = 0.12
        if "reheat_valve_stuck" in self.faults:
            for k in list(p.keys()):
                if k.startswith("terminal_unit_heating_valve_position_command"):
                    p[k] = 95.0
            for k in list(p.keys()):
                if k.startswith("terminal_unit_discharge_air_temperature"):
                    p[k] = (p.get(k) or 18) + 6.0
        if "static_sensor_drift" in self.faults:
            p["discharge_air_static_pressure_sensed"] = (p.get("discharge_air_static_pressure") or 800) + 180
        else:
            p["discharge_air_static_pressure_sensed"] = p.get("discharge_air_static_pressure")
        if "mat_sensor_fail" in self.faults:
            p["mixed_air_temperature"] = (p.get("mixed_air_temperature") or 18) - 5.0
        if "zone_sensor_bias" in self.faults:
            for k in list(p.keys()):
                if k.startswith("zone_air_temperature@") or k.startswith("zone:"):
                    p[k] = (p.get(k) or 22) + 2.0
        if "simultaneous_heat_cool" in self.faults:
            p["terminal_unit_heating_valve_position_command@SPACE1-1"] = max(
                p.get("terminal_unit_heating_valve_position_command@SPACE1-1") or 0, 75.0
            )
            sp = p.get("discharge_air_temperature_setpoint") or 12.8
            p["discharge_air_temperature"] = sp - 1.5
        for uri, val in self.overrides.items():
            p[uri] = val
        return p

    def _evaluate_alarms(self, pts: dict[str, float]) -> None:
        rules = [
            ("ALM-DAT", "AHU DAT high", lambda: (pts.get("discharge_air_temperature") or 0) > (pts.get("discharge_air_temperature_setpoint") or 12.8) + 2.0),
            ("ALM-SAP", "Static pressure low", lambda: (pts.get("discharge_air_static_pressure") or 999) < 500),
            ("ALM-VFD", "Fan VFD derate", lambda: "fan_vfd_fault" in self.faults),
            ("ALM-ZONE", "Zone temperature out of band", lambda: any(
                (v < 21.1 or v > 23.9)
                for k, v in pts.items()
                if k.startswith("zone_air_temperature@") or k.startswith("zone:")
            )),
            ("ALM-OA", "OA damper low", lambda: (pts.get("outdoor_air_intake_damper_position") or 50) < 10.0),
        ]
        active_ids = set()
        for aid, title, fn in rules:
            if fn():
                active_ids.add(aid)
                if aid not in self.acked and aid not in self.resets:
                    if not any(a.get("id") == aid for a in self.alarms):
                        self.alarms.append(
                            {
                                "id": aid,
                                "title": title,
                                "severity": "major" if "VFD" in aid else "warning",
                                "acked": False,
                                "active": True,
                                "since_idx": self.idx,
                            }
                        )
        for a in self.alarms:
            a["active"] = a["id"] in active_ids
            if a["id"] in self.acked:
                a["acked"] = True

    def tick(self, steps: int = 1) -> None:
        if self.paused and self.mode != "step":
            return
        horizon = max(self.horizon(), 1)
        self.idx = (self.idx + steps) % horizon
        pts = self.points_by_role()
        self._evaluate_alarms(pts)
        self.session_log.append({"t": self.clock_iso(), "event": "tick", "idx": self.idx})
        if self.mode == "step":
            self.paused = True

    def clock_iso(self) -> str:
        stamps = self._bundle.get("timeseries", {}).get("timestamps") or []
        if stamps:
            return stamps[self.idx % len(stamps)]
        start = datetime(2026, 1, 14)
        return (start + timedelta(minutes=self.idx * self.interval_minutes())).isoformat(timespec="minutes")

    def inject_fault(self, fault_id: str, active: bool) -> None:
        if fault_id not in FAULT_CATALOG:
            raise ValueError(fault_id)
        if active:
            self.faults.add(fault_id)
            self.session_log.append({"t": self.clock_iso(), "event": "fault_on", "fault": fault_id})
        else:
            self.faults.discard(fault_id)
            self.session_log.append({"t": self.clock_iso(), "event": "fault_off", "fault": fault_id})
        self._evaluate_alarms(self.points_by_role())

    def ack_alarm(self, alarm_id: str) -> None:
        self.acked.add(alarm_id)
        for a in self.alarms:
            if a["id"] == alarm_id:
                a["acked"] = True

    def reset_alarm(self, alarm_id: str) -> None:
        self.resets.add(alarm_id)
        self.alarms = [a for a in self.alarms if a["id"] != alarm_id]
        self.acked.discard(alarm_id)

    def push_undo(self) -> None:
        self.undo_stack.append(copy.copy(self.overrides))

    def undo(self) -> bool:
        if not self.undo_stack:
            return False
        self.overrides = self.undo_stack.pop()
        return True

    def write_override(self, key: str, value: float) -> None:
        self.push_undo()
        self.overrides[key] = value
        self.session_log.append({"t": self.clock_iso(), "event": "write", "key": key, "value": value})

    def state(self) -> dict[str, Any]:
        pts = self.points_by_role()
        fan = (self._bundle.get("curves", {}).get("fans") or [{}])[0]
        pump = (self._bundle.get("curves", {}).get("pumps") or [{}])[0]
        fop = None
        if self.functional_evidence:
            mc = self.functional_evidence.get("max_cool") or {}
            if mc.get("fan_operating_point"):
                fop = mc["fan_operating_point"]
            elif (self.functional_evidence.get("recirc") or {}).get("fan_operating_point"):
                fop = self.functional_evidence["recirc"]["fan_operating_point"]
        if fop is None:
            fop = self._live_fan_operating_point(pts, fan)
        pop = None
        if self.functional_evidence:
            pop = (self.functional_evidence.get("max_cool") or {}).get("pump_operating_point") or (
                self.functional_evidence.get("recirc") or {}
            ).get("pump_operating_point")
        if pop is None:
            pop = self._live_pump_operating_point(pts, pump)
        return {
            "clock": self.clock_iso(),
            "idx": self.idx,
            "interval_minutes": self.interval_minutes(),
            "resolution": (self._bundle.get("timeseries") or {}).get("resolution", "minute"),
            "paused": self.paused,
            "speed": self.speed,
            "mode": self.mode,
            "lab_mode": self.lab_mode,
            "role": self.role,
            "units": self.units,
            "points": pts,
            "points_by_rdf": self._rdf_map(pts),
            "faults_active": sorted(self.faults),
            "fault_catalog": FAULT_CATALOG,
            "alarms": self.alarms,
            "fan_curve": fan,
            "pump_curve": pump,
            "fan_operating_point": fop,
            "pump_operating_point": pop,
            "functional_tests": self.functional_evidence,
            "permissives": self._permissives(),
            "equipment_tree": self._bundle.get("equipment_tree"),
            "site_meta": self._bundle.get("site_meta"),
            "pid_bindings": self._bundle.get("pid_bindings") or [],
            "claim": self._bundle.get("claim"),
            "openfdd": self._bundle.get("openfdd"),
        }

    def _rdf_map(self, pts: dict[str, float]) -> list[dict[str, Any]]:
        rows = []
        for s in self._bundle.get("timeseries", {}).get("series", []):
            role = s.get("role")
            val = pts.get(role)
            if val is None:
                continue
            rows.append(
                {
                    "rdf_point_uri": s.get("rdf_point_uri"),
                    "role": role,
                    "label": s.get("label"),
                    "unit_si": s.get("unit_si"),
                    "value": val,
                }
            )
        return rows

    def _permissives(self) -> dict[str, bool]:
        return {
            "fan_start": "fan_vfd_fault" not in self.faults,
            "economizer": "stuck_oa_damper" not in self.faults and "economizer_disabled" not in self.faults,
            "cooling": "leaking_cooling_valve" not in self.faults,
            "static_reset": "static_sensor_drift" not in self.faults,
        }