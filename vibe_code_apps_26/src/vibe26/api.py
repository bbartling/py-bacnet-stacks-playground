"""FastAPI dashboard + lab bundle replay."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .export_lab import load_lab_bundle
from .fdd_rules import run_all_rules

STATIC_DIR = Path(__file__).resolve().parents[2] / "static"


class WriteSimBody(BaseModel):
    rdf_point_uri: str
    value: float
    priority: int = Field(default=8, ge=1, le=16)


def create_app(bundle_path: Path | None = None) -> FastAPI:
    path = bundle_path or Path(__file__).resolve().parents[2] / "fixtures" / "lab_bundle.json"
    app = FastAPI(title="Vibe 26 RDF EnergyPlus Lab", version="0.1.0")
    app.state.bundle_path = path
    app.state._overrides: dict[str, float] = {}

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True, "bundle": str(path)}

    @app.get("/api/bundle")
    def get_bundle() -> dict:
        return load_lab_bundle(path)

    @app.get("/api/fdd")
    def get_fdd() -> dict:
        b = load_lab_bundle(path)
        results = run_all_rules(b)
        return {"results": results, "passed": all(r["passed"] for r in results)}

    @app.post("/api/sim/write")
    def sim_write(body: WriteSimBody) -> dict:
        """BACnet/UI writes land only on the in-memory replay buffer."""
        if body.rdf_point_uri not in {s.get("rdf_point_uri") for s in load_lab_bundle(path).get("timeseries", {}).get("series", [])}:
            raise HTTPException(status_code=404, detail="Unknown RDF point")
        app.state._overrides[body.rdf_point_uri] = body.value
        return {"ok": True, "rdf_point_uri": body.rdf_point_uri, "value": body.value, "priority": body.priority}

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    return app