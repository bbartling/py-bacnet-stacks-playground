"""Lightweight replay plant with fault injection and alarms."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .export_lab import load_lab_bundle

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
}


@dataclass
class SimRuntime:
    bundle_path: str
    idx: int = 0
    paused: bool = True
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
    _bundle: dict[str, Any] = field(default_factory=dict, repr=False)

    def load(self) -> None:
        if self.bundle_path:
            self._bundle = load_lab_bundle(Path(self.bundle_path))
        else:
            self._bundle = load_lab_bundle()

    def _series(self, role: str) -> list[float]:
        for s in self._bundle.get("timeseries", {}).get("series", []):
            if s.get("role") == role:
                return list(s.get("values") or [])
        return []

    def _base(self, role: str) -> float | None:
        vals = self._series(role)
        if not vals:
            return None
        return float(vals[self.idx % len(vals)])

    def points_by_role(self) -> dict[str, float]:
        roles = {
            "outdoor_air_temp",
            "ahu_discharge_air_temp",
            "ahu_discharge_air_temp_sp",
            "ahu_static_pressure",
            "ahu_supply_air_flow",
            "ahu_supply_fan_speed",
            "ahu_outdoor_air_flow",
            "mixed_air_temp",
            "return_air_temp",
            "exhaust_air_flow",
        }
        out: dict[str, float] = {}
        for r in roles:
            v = self._base(r)
            if v is not None:
                out[r] = v
        for s in self._bundle.get("timeseries", {}).get("series", []):
            role = str(s.get("role"))
            if role in out:
                continue
            v = self._base(role)
            if v is not None:
                out[role] = v
        # Derived baselines
        oa = out.get("outdoor_air_temp") or self._base("outdoor_air_temp") or 10.0
        ra = oa + 11.0
        out.setdefault("return_air_temp", ra)
        out.setdefault("mixed_air_temp", 0.35 * oa + 0.65 * ra)
        out.setdefault("exhaust_air_flow", (out.get("ahu_outdoor_air_flow") or 0.5) * 0.85)
        return self._apply_faults(out)

    def _apply_faults(self, pts: dict[str, float]) -> dict[str, float]:
        p = dict(pts)
        if "stuck_oa_damper" in self.faults:
            p["ahu_outdoor_air_flow"] = (p.get("ahu_outdoor_air_flow") or 0.4) * 0.35
            p["mixed_air_temp"] = (p.get("mixed_air_temp") or 20) + 2.5
        if "leaking_cooling_valve" in self.faults:
            sp = p.get("ahu_discharge_air_temp_sp") or 12.8
            p["ahu_discharge_air_temp"] = max(p.get("ahu_discharge_air_temp") or sp, sp + 2.2)
        if "failed_dat_sensor" in self.faults:
            p["ahu_discharge_air_temp_sensed"] = (p.get("ahu_discharge_air_temp") or 13) + 4.0
        else:
            p["ahu_discharge_air_temp_sensed"] = p.get("ahu_discharge_air_temp")
        if "fan_vfd_fault" in self.faults:
            p["ahu_supply_air_flow"] = (p.get("ahu_supply_air_flow") or 2.4) * 0.45
            p["ahu_supply_fan_speed"] = (p.get("ahu_supply_fan_speed") or 85) * 0.45
            p["ahu_static_pressure"] = (p.get("ahu_static_pressure") or 800) * 0.55
        if "vav_damper_stuck" in self.faults:
            for k in list(p.keys()):
                if k == "vav_discharge_air_flow" or k.startswith("vav_flow:"):
                    p[k] = 0.12
        if "reheat_valve_stuck" in self.faults:
            p["vav_reheat_valve"] = 95.0
            for k in list(p.keys()):
                if "vav_discharge_air_temp" in k or k == "vav_discharge_air_temp":
                    p[k] = (p.get(k) or 18) + 6.0
        if "static_sensor_drift" in self.faults:
            p["ahu_static_pressure_sensed"] = (p.get("ahu_static_pressure") or 800) + 180
        else:
            p["ahu_static_pressure_sensed"] = p.get("ahu_static_pressure")
        if "mat_sensor_fail" in self.faults:
            p["mixed_air_temp"] = (p.get("mixed_air_temp") or 18) - 5.0
        if "zone_sensor_bias" in self.faults:
            for k in list(p.keys()):
                if k == "zone_air_temp" or "zone:" in k:
                    p[k] = (p.get(k) or 22) + 2.0
        if "simultaneous_heat_cool" in self.faults:
            p["vav_reheat_valve"] = max(p.get("vav_reheat_valve") or 0, 75.0)
            sp = p.get("ahu_discharge_air_temp_sp") or 12.8
            p["ahu_discharge_air_temp"] = sp - 1.5
        for uri, val in self.overrides.items():
            p[uri] = val
        return p

    def _evaluate_alarms(self, pts: dict[str, float]) -> None:
        rules = [
            ("ALM-DAT", "AHU DAT high", lambda: (pts.get("ahu_discharge_air_temp") or 0) > (pts.get("ahu_discharge_air_temp_sp") or 12.8) + 2.0),
            ("ALM-SAP", "Static pressure low", lambda: (pts.get("ahu_static_pressure") or 999) < 500),
            ("ALM-VFD", "Fan VFD derate", lambda: "fan_vfd_fault" in self.faults),
            ("ALM-ZONE", "Zone temperature out of band", lambda: any(
                (v < 21.1 or v > 23.9)
                for k, v in pts.items()
                if k == "zone_air_temp" or "zone:" in k
            )),
            ("ALM-OA", "OA flow low", lambda: (pts.get("ahu_outdoor_air_flow") or 1) < 0.15),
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
        horizon = len(self._series("ahu_discharge_air_temp") or [0]) or 168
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
        return (start + timedelta(hours=self.idx)).isoformat(timespec="minutes")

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
        return {
            "clock": self.clock_iso(),
            "idx": self.idx,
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
            "permissives": self._permissives(),
            "equipment_tree": self._bundle.get("equipment_tree"),
            "claim": self._bundle.get("claim"),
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