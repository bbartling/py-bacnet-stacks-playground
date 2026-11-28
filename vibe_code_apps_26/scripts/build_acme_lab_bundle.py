#!/usr/bin/env python3
"""Import Alfalfa ACME design_values + scenario CSVs into fixtures/lab_bundle.json."""

from __future__ import annotations

from pathlib import Path

from vibe26.alfalfa_import import build_lab_bundle_from_acme_fixtures
from vibe26.export_lab import write_lab_bundle

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "fixtures" / "lab_bundle.json"


def main() -> None:
    bundle = build_lab_bundle_from_acme_fixtures(dest_bundle=DEST)
    write_lab_bundle(bundle, DEST)
    fan = bundle["curves"]["fans"][0]
    pump = bundle["curves"]["pumps"][0]
    flow = next(
        s
        for s in bundle["timeseries"]["series"]
        if s["role"] == "discharge_air_volume_flow_rate" and not s.get("energyplus_zone")
    )
    print(f"Wrote {DEST}")
    print(f"  fan provenance: {fan.get('provenance')}")
    print(f"  pump provenance: {pump.get('provenance')}")
    print(f"  design flow m³/s: {fan['design']['design_flow_m3s']:.3f}")
    print(f"  replay max supply m³/s: {max(flow['values']):.3f}")


if __name__ == "__main__":
    main()