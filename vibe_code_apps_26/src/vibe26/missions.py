"""Guided missions / commissioning functional tests."""

from __future__ import annotations

from typing import Any

from .fdd_rules import run_all_rules
from .sim_engine import SimRuntime

MISSIONS: list[dict[str, Any]] = [
    {"id": "M1", "title": "Economizer permissive test", "rule": "economizer"},
    {"id": "M2", "title": "Static pressure reset tracking", "rule": "ahu_static"},
    {"id": "M3", "title": "VAV minimum airflow tracking", "rule": "vav_flow"},
    {"id": "M4", "title": "Reheat functional test", "rule": "sim_hc"},
    {"id": "M5", "title": "Zone comfort band 21.1–23.9 °C", "rule": "zone_temp"},
    {"id": "M6", "title": "DAT deviation limit", "rule": "ahu_dat"},
    {"id": "G7", "title": "Supply fan curve operating point", "type": "fan_op"},
    {"id": "G8", "title": "OA damper stroke response", "type": "oa_stroke"},
    {"id": "G9", "title": "Filter DP alarm", "type": "filter"},
    {"id": "G10", "title": "Alarm ack / reset discipline", "type": "alarm_discipline"},
    {"id": "G11", "title": "Commissioning sign-off (all prior)", "type": "rollup"},
]


def _fan_op(sim: SimRuntime) -> dict[str, Any]:
    pts = sim.points_by_role()
    flow = pts.get("discharge_air_volume_flow_rate") or 0
    design = 2.55
    passed = 0.3 <= flow / design <= 1.1
    return {
        "rule_id": "M-G7",
        "title": "Supply fan curve operating point",
        "passed": passed,
        "summary": f"Flow ratio {flow/design:.2f}",
        "details": {"flow_m3s": flow, "design_m3s": design},
    }


def run_missions(sim: SimRuntime) -> list[dict[str, Any]]:
    bundle = sim._bundle
    fdd = {r["rule_id"]: r for r in run_all_rules(bundle)}
    # Re-run zone/dat with live sim faults via synthetic bundle overlay
    overlay = dict(bundle)
    ts = dict(overlay.get("timeseries") or {})
    series = []
    pts = sim.points_by_role()
    for s in ts.get("series") or []:
        role = s.get("role")
        if role in pts:
            copy_s = dict(s)
            copy_s["values"] = [pts[role]] * 24
            series.append(copy_s)
        else:
            series.append(s)
    ts["series"] = series
    overlay["timeseries"] = ts
    live_rules = {r["rule_id"]: r for r in run_all_rules(overlay)}

    results: list[dict[str, Any]] = []
    mission_pass: dict[str, bool] = {}
    for m in MISSIONS:
        if m.get("rule"):
            rid_map = {
                "economizer": "FDD-OA" if "FDD-OA" in live_rules else None,
                "ahu_static": "FDD-AHU-SAP",
                "vav_flow": "FDD-VAV-FLOW",
                "sim_hc": "FDD-SIM-HC",
                "zone_temp": "FDD-ZONE-T",
                "ahu_dat": "FDD-AHU-DAT",
            }
            key = m["rule"]
            if key == "economizer":
                damper = pts.get("outdoor_air_intake_damper_position") or 0
                passed = sim._permissives().get("economizer", False) and damper > 10
                row = {
                    "mission_id": m["id"],
                    "title": m["title"],
                    "passed": passed,
                    "summary": "OA flow and permissive OK" if passed else "Economizer blocked or OA low",
                }
            else:
                rid = rid_map.get(key)
                base = live_rules.get(rid) if rid else fdd.get(rid)
                passed = bool(base and base.get("passed"))
                row = {
                    "mission_id": m["id"],
                    "title": m["title"],
                    "passed": passed,
                    "summary": base.get("summary") if base else "n/a",
                }
        elif m["type"] == "fan_op":
            r = _fan_op(sim)
            passed = r["passed"]
            row = {"mission_id": m["id"], "title": m["title"], "passed": passed, "summary": r["summary"]}
        elif m["type"] == "oa_stroke":
            passed = "stuck_oa_damper" not in sim.faults
            row = {"mission_id": m["id"], "title": m["title"], "passed": passed, "summary": "OA damper not stuck" if passed else "Stuck fault active"}
        elif m["type"] == "filter":
            passed = "filter_dp_high" not in sim.faults
            row = {"mission_id": m["id"], "title": m["title"], "passed": passed, "summary": "No filter DP fault"}
        elif m["type"] == "alarm_discipline":
            active_unacked = [a for a in sim.alarms if a.get("active") and not a.get("acked")]
            passed = len(active_unacked) == 0
            row = {"mission_id": m["id"], "title": m["title"], "passed": passed, "summary": f"{len(active_unacked)} unacked active alarms"}
        elif m["type"] == "rollup":
            passed = all(mission_pass.values()) if mission_pass else False
            row = {"mission_id": m["id"], "title": m["title"], "passed": passed, "summary": "All guided labs pass" if passed else "Incomplete"}
        else:
            row = {"mission_id": m["id"], "title": m["title"], "passed": False, "summary": "Unknown"}
        mission_pass[m["id"]] = row["passed"]
        results.append(row)
    return results


COMMISSIONING_CHECKS: list[dict[str, str]] = [
    {"id": "C01", "item": "Verify OA/RA damper stroke"},
    {"id": "C02", "item": "Mixed-air temperature sensor"},
    {"id": "C03", "item": "Filter DP switches"},
    {"id": "C04", "item": "Cooling valve leakage test"},
    {"id": "C05", "item": "DAT sensor vs calibration"},
    {"id": "C06", "item": "Supply fan VFD ramp"},
    {"id": "C07", "item": "Duct static control tuning"},
    {"id": "C08", "item": "VAV box minimum flow"},
    {"id": "C09", "item": "Reheat valve stroke"},
    {"id": "C10", "item": "Zone temp sensor spot check"},
    {"id": "C11", "item": "Economizer changeover"},
    {"id": "C12", "item": "Alarm annunciation test"},
    {"id": "C13", "item": "Night setback / schedule"},
    {"id": "C14", "item": "As-built RDF point mapping"},
]