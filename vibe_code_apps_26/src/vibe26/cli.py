"""CLI: lab run, serve, bacnet bridge."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import uvicorn

from .api import create_app
from .export_lab import build_lab_bundle, write_lab_bundle
from .pipeline import run_lab


def _cmd_lab_run(args: argparse.Namespace) -> int:
    out = Path(args.out)
    epw = Path(args.epw) if args.epw else None
    bundle = run_lab(
        out,
        rdf_path=Path(args.rdf) if args.rdf else None,
        epw_path=epw,
        run_sim=not args.no_eplus,
    )
    sim = bundle.get("simulation") or {}
    ok = True
    if sim.get("ran"):
        ok = sim.get("returncode") == 0
    print(json.dumps({"ok": ok, "out": str(out), "simulation": sim}, indent=2))
    return 0 if ok else 1


def _cmd_fixture(args: argparse.Namespace) -> int:
    dest = Path(args.out)
    if args.from_alfalfa_run:
        from .alfalfa_import import write_alfalfa_fixture

        bundle = write_alfalfa_fixture(
            Path(args.from_alfalfa_run),
            dest,
            rdf_path=Path(args.rdf) if args.rdf else None,
            fixture_minutes=int(args.fixture_minutes),
            fixture_day=int(args.fixture_day),
        )
        print(f"Wrote {dest} (alfalfa E+ replay, {len(bundle.get('timeseries', {}).get('series', []))} series)")
        return 0
    bundle = build_lab_bundle(None)
    write_lab_bundle(bundle, dest)
    print(f"Wrote {dest}")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    bundle = Path(args.bundle) if args.bundle else None
    app = create_app(bundle)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


def _cmd_bacnet(args: argparse.Namespace) -> int:
    from .bacnet_bridge import run_bacnet_lab

    run_bacnet_lab(Path(args.bundle), argv=args.bacnet_args)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vibe26", description="RDF → EnergyPlus VAV lab")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_lab = sub.add_parser("lab", help="Lab pipeline")
    lab_sub = p_lab.add_subparsers(dest="lab_cmd", required=True)
    run_p = lab_sub.add_parser("run", help="RDF → IDF → optional E+ → bundle")
    run_p.add_argument("--rdf", default="")
    run_p.add_argument("--out", default=".artifacts/vibe26_lab")
    run_p.add_argument(
        "--epw",
        default="",
        help="Weather file (default: bundled slice or VIBE26_EPW env)",
    )
    run_p.add_argument("--no-eplus", action="store_true", help="Skip EnergyPlus; export fixture bundle")
    run_p.set_defaults(func=_cmd_lab_run)

    fix_p = lab_sub.add_parser("fixture", help="Write committed-style lab_bundle.json")
    fix_p.add_argument("--out", default="fixtures/lab_bundle.json")
    fix_p.add_argument(
        "--from-alfalfa-run",
        default="",
        help="EnergyPlus run dir (Alfalfa ACME / office_2story_cz6a preset, PR #16)",
    )
    fix_p.add_argument("--rdf", default="", help="RDF turtle override")
    fix_p.add_argument("--fixture-minutes", type=int, default=1440, help="Replay length (default 1 day @ 1 min)")
    fix_p.add_argument("--fixture-day", type=int, default=6, help="Calendar day of annual sim for fixture slice")
    fix_p.set_defaults(func=_cmd_fixture)

    serve_p = sub.add_parser("serve", help="Web dashboard")
    serve_p.add_argument("--host", default="127.0.0.1")
    serve_p.add_argument("--port", type=int, default=8026)
    serve_p.add_argument("--bundle", default="")
    serve_p.set_defaults(func=_cmd_serve)

    bac_p = sub.add_parser("bacnet", help="Expose lab points over BACnet/IP")
    bac_p.add_argument("--bundle", default="fixtures/lab_bundle.json")
    bac_p.add_argument("bacnet_args", nargs=argparse.REMAINDER, help="BACpypes3 args after --")
    bac_p.set_defaults(func=_cmd_bacnet)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())