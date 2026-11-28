"""FastAPI dashboard + interactive sim API."""

from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .airside_tests import run_airside_suite
from .domain_sim import LabTwin
from .export_lab import load_lab_bundle
from .fdd_rules import run_all_rules
from .functional_tests import (
    PhaseEvidence,
    evidence_to_dict,
    run_ahu_recirc,
    run_functional_suite,
    run_vav_max_cool,
)
from .hook_runner import BUILTIN_HOOKS, evaluate_builtin_hooks
from .missions import COMMISSIONING_CHECKS, MISSIONS, run_missions
from .waterside_tests import run_waterside_suite

STATIC_DIR = Path(__file__).resolve().parents[2] / "static"


class WriteSimBody(BaseModel):
    key: str
    value: float


class FaultBody(BaseModel):
    fault_id: str
    active: bool = True


class AlarmBody(BaseModel):
    alarm_id: str


class ControlBody(BaseModel):
    paused: bool | None = None
    speed: float | None = Field(default=None, ge=0.25, le=60)
    mode: str | None = None
    lab_mode: str | None = None
    role: str | None = None
    units: str | None = None
    idx: int | None = None


def _apply_control(domain: str, lab: LabTwin, body: ControlBody) -> None:
    rt = lab.air if domain == "airside" else lab.water
    if body.paused is not None:
        rt.control(paused=body.paused)
    if body.speed is not None:
        rt.control(speed=body.speed)
    if body.mode is not None:
        rt.control(mode=body.mode)
    if body.lab_mode is not None:
        lab.air._core.lab_mode = body.lab_mode
    if body.role is not None:
        lab.air._core.role = body.role
    if body.units is not None:
        rt.control(units=body.units)
        other = lab.water if domain == "airside" else lab.air
        other.control(units=body.units)
    if body.idx is not None:
        lab.air._core.idx = body.idx
        lab.water.sync_from(lab.air)


def create_app(bundle_path: Path | None = None, *, auto_tick: bool = True) -> FastAPI:
    path = bundle_path or Path(__file__).resolve().parents[2] / "fixtures" / "lab_bundle.json"
    lab = LabTwin(str(path))
    runtime = lab.air._core
    ticker_stop = threading.Event()

    def ticker_loop() -> None:
        while not ticker_stop.is_set():
            if not lab.air._core.paused and lab.air._core.mode == "auto":
                steps = max(1, int(lab.air._core.speed))
                lab.tick_both(steps)
            ticker_stop.wait(1.0 / max(lab.air._core.speed, 0.25))

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if auto_tick:
            th = threading.Thread(target=ticker_loop, daemon=True)
            th.start()
        yield
        ticker_stop.set()

    app = FastAPI(title="ACME Building — Vibe 26 functional test lab", version="0.2.0", lifespan=lifespan)
    app.state.runtime = runtime
    app.state.lab = lab
    app.state.bundle_path = path

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True, "bundle": str(path)}

    @app.get("/api/bundle")
    def get_bundle() -> dict:
        return load_lab_bundle(path)

    @app.get("/api/sim/state")
    def sim_state() -> dict:
        return runtime.state()

    @app.post("/api/sim/control")
    def sim_control(body: ControlBody) -> dict:
        if body.paused is not None:
            runtime.paused = body.paused
        if body.speed is not None:
            runtime.speed = body.speed
        if body.mode is not None:
            runtime.mode = body.mode
        if body.lab_mode is not None:
            runtime.lab_mode = body.lab_mode
        if body.role is not None:
            runtime.role = body.role
        if body.units is not None:
            runtime.units = body.units
        if body.idx is not None:
            runtime.idx = body.idx
        return runtime.state()

    @app.post("/api/sim/tick")
    def sim_tick(steps: int = 1) -> dict:
        runtime.tick(steps)
        return runtime.state()

    @app.post("/api/sim/fault")
    def sim_fault(body: FaultBody) -> dict:
        try:
            runtime.inject_fault(body.fault_id, body.active)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return runtime.state()

    @app.post("/api/sim/write")
    def sim_write(body: WriteSimBody) -> dict:
        runtime.write_override(body.key, body.value)
        return runtime.state()

    @app.post("/api/sim/undo")
    def sim_undo() -> dict:
        runtime.undo()
        return runtime.state()

    @app.post("/api/sim/alarm/ack")
    def alarm_ack(body: AlarmBody) -> dict:
        runtime.ack_alarm(body.alarm_id)
        return runtime.state()

    @app.post("/api/sim/alarm/reset")
    def alarm_reset(body: AlarmBody) -> dict:
        runtime.reset_alarm(body.alarm_id)
        return runtime.state()

    @app.get("/api/sim/session-log")
    def session_log() -> dict:
        return {"events": runtime.session_log[-500:]}

    @app.get("/api/fdd")
    def get_fdd() -> dict:
        b = load_lab_bundle(path)
        results = run_all_rules(b)
        return {"results": results, "passed": all(r["passed"] for r in results)}

    @app.get("/api/missions")
    def missions() -> dict:
        rows = run_missions(runtime)
        return {"missions": MISSIONS, "results": rows, "passed": all(r["passed"] for r in rows)}

    @app.get("/api/commissioning")
    def commissioning() -> dict:
        state = runtime.state()
        pts = state["points"]
        checklist = []
        for row in COMMISSIONING_CHECKS:
            passed = True
            if row["id"] == "C07":
                passed = 400 <= (pts.get("discharge_air_static_pressure") or 0) <= 1200
            if row["id"] == "C11":
                passed = runtime._permissives().get("economizer", False)
            checklist.append({**row, "passed": passed})
        return {"checks": checklist, "passed": all(c["passed"] for c in checklist)}

    @app.get("/api/hooks")
    def hooks_catalog() -> dict:
        return {"hooks": BUILTIN_HOOKS}

    @app.post("/api/hooks/run")
    def hooks_run() -> dict:
        results = evaluate_builtin_hooks(runtime.points_by_role())
        return {"results": results, "passed": all(r["passed"] for r in results)}

    @app.post("/api/functional/recirc")
    def functional_recirc() -> dict:
        bundle = load_lab_bundle(path)
        recirc = run_ahu_recirc(bundle)
        runtime.functional_evidence = {"recirc": evidence_to_dict(recirc)}
        return runtime.functional_evidence

    @app.post("/api/functional/max-cool")
    def functional_max_cool() -> dict:
        bundle = load_lab_bundle(path)
        prior = runtime.functional_evidence or {}
        recirc = None
        if prior.get("recirc"):
            r = prior["recirc"]
            recirc = PhaseEvidence(
                test_id="ahu.recirc",
                title=r.get("title", ""),
                passed=bool(r.get("passed")),
                summary=r.get("summary", ""),
                fan_operating_point=r.get("fan_operating_point") or {},
                pump_operating_point=r.get("pump_operating_point") or {},
            )
        max_cool = run_vav_max_cool(bundle, recirc=recirc)
        runtime.functional_evidence = {
            **prior,
            "max_cool": evidence_to_dict(max_cool),
            "passed": bool((prior.get("recirc") or {}).get("passed")) and max_cool.passed,
        }
        return runtime.functional_evidence

    @app.post("/api/functional/run")
    def functional_run() -> dict:
        bundle = load_lab_bundle(path)
        suite = run_functional_suite(bundle)
        runtime.functional_evidence = suite
        return suite

    # --- Split T&B domains (airside vs waterside) ---

    @app.get("/api/airside/state")
    def air_state() -> dict:
        return lab.air.state()

    @app.get("/api/waterside/state")
    def water_state() -> dict:
        return lab.water.state()

    @app.post("/api/airside/control")
    def air_control(body: ControlBody) -> dict:
        _apply_control("airside", lab, body)
        return lab.air.state()

    @app.post("/api/waterside/control")
    def water_control(body: ControlBody) -> dict:
        _apply_control("waterside", lab, body)
        return lab.water.state()

    @app.post("/api/airside/tick")
    def air_tick(steps: int = 1) -> dict:
        lab.tick_both(steps)
        return lab.air.state()

    @app.post("/api/waterside/tick")
    def water_tick(steps: int = 1) -> dict:
        lab.tick_both(steps)
        return lab.water.state()

    @app.post("/api/airside/fault")
    def air_fault(body: FaultBody) -> dict:
        try:
            lab.air.inject_fault(body.fault_id, body.active)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return lab.air.state()

    @app.post("/api/waterside/fault")
    def water_fault(body: FaultBody) -> dict:
        try:
            lab.water.inject_fault(body.fault_id, body.active)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return lab.water.state()

    @app.post("/api/airside/write")
    def air_write(body: WriteSimBody) -> dict:
        lab.air.write_override(body.key, body.value)
        return lab.air.state()

    @app.post("/api/waterside/write")
    def water_write(body: WriteSimBody) -> dict:
        lab.water.write_override(body.key, body.value)
        return lab.water.state()

    @app.post("/api/airside/tests/run")
    def air_tests_run() -> dict:
        bundle = load_lab_bundle(path)
        suite = run_airside_suite(bundle)
        lab.air.functional_evidence = suite
        return suite

    @app.post("/api/waterside/tests/run")
    def water_tests_run() -> dict:
        bundle = load_lab_bundle(path)
        suite = run_waterside_suite(bundle)
        lab.water.functional_evidence = suite
        return suite

    @app.get("/airside")
    def airside_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "airside.html")

    @app.get("/waterside")
    def waterside_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "waterside.html")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "hub.html")

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    return app