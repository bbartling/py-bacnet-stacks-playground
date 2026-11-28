"""End-to-end RDF → IDF → EnergyPlus → lab bundle."""

from __future__ import annotations

from pathlib import Path

from .energyplus_runner import energyplus_available, run_energyplus
from .export_lab import build_lab_bundle, resolve_epw_path, write_lab_bundle
from .idf_builder import build_idf_from_rdf
from .rdf_model import load_rdf, terminal_inventory
from .sizing import parse_sizing_inventory, write_inventory_json


def run_lab(
    out_dir: Path,
    *,
    rdf_path: Path | None = None,
    epw_path: Path | None = None,
    run_sim: bool = True,
) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    model = load_rdf(rdf_path)
    idf = build_idf_from_rdf(model, out_dir / "generated.idf")
    run_dir = out_dir / "eplus_out"
    epw = resolve_epw_path(epw_path)

    sim_meta = {"ran": False, "returncode": None, "epw": str(epw)}
    if run_sim and energyplus_available():
        inventory = terminal_inventory(model)
        if len(inventory) > len({row["zone"] for row in inventory}):
            sizing_dir = out_dir / "group_sizing"
            sizing_idf = build_idf_from_rdf(model, sizing_dir / "groups.idf", sizing_pass=True)
            sizing_proc = run_energyplus(sizing_idf, epw, sizing_dir)
            if sizing_proc.returncode:
                raise RuntimeError(f"EnergyPlus group sizing failed. See {sizing_dir / 'eplusout.err'}")
            sizing = parse_sizing_inventory(sizing_dir, sim_returncode=sizing_proc.returncode)
            build_idf_from_rdf(model, idf, sizing=sizing)
        proc = run_energyplus(idf, epw, run_dir)
        sim_meta = {"ran": True, "returncode": proc.returncode, "epw": str(epw)}
        inv = parse_sizing_inventory(run_dir, sim_returncode=proc.returncode)
        write_inventory_json(inv, out_dir / "sizing_inventory.json")
    elif run_sim:
        sim_meta = {"ran": False, "returncode": None, "reason": "ENERGYPLUS_EXE not found — fixture export only"}

    bundle = build_lab_bundle(run_dir if sim_meta.get("ran") and sim_meta.get("returncode") == 0 else None, rdf_path=rdf_path)
    bundle["simulation"] = sim_meta
    write_lab_bundle(bundle, out_dir / "lab_bundle.json")
    return bundle