# Vibe 26 — RDF to EnergyPlus VAV simulation lab

Self-contained lab that maps a **Brick / Haystack-tagged RDF** office model to a **conceptual autosized VAV** EnergyPlus run (5Zone prototype surrogate), parses sizing, exports **fan curves** and **RDF-mapped timeseries**, and serves a **CSP-safe** web dashboard with FDD rule prototyping and optional **BACpypes3** points.

Generic names only — no real sites or hostnames.

## Quick start (local)

```bash
cd vibe_code_apps_26
pip install -e ".[dev]"
python -m vibe26.cli lab fixture --out fixtures/lab_bundle.json
vibe26 serve --port 8026
```

Open http://127.0.0.1:8026/

**Ops Lab UI:** tabbed simulator (P&amp;ID + VAV grid + 4-lane trends), Operator HMI, **Fault Lab** (14 injectable faults), **Commissioning** (14 checks), **Missions/G1–G11**, **Hook validation** (NF-style JS hooks), session log export, Auto/Step/Manual modes, pause **1×/10×/60×**.

### Full pipeline (needs EnergyPlus 26.x)

```bash
export ENERGYPLUS_EXE=/path/to/energyplus
python -m vibe26.cli lab run --out .artifacts/vibe26_lab
vibe26 serve --bundle .artifacts/vibe26_lab/lab_bundle.json
```

### Docker (dashboard + fixtures, no EnergyPlus in image)

```bash
docker build -t vibe26-lab .
docker run --rm -p 8026:8026 vibe26-lab
```

### Optional BACnet

```bash
pip install -e ".[bacnet]"
vibe26 bacnet --bundle fixtures/lab_bundle.json -- \
  --name LabAHU --instance 26001 --address 192.168.204.26/24:47808
```

Writes affect the replay buffer only (not a live BAS).

## What ships

| Piece | Path |
| --- | --- |
| Sample RDF (2-story ~100k ft² office) | `assets/office_generic_sample.ttl` |
| Prototype IDF base | `assets/prototype_office_vav.idf` |
| CI fixture bundle (no E+) | `fixtures/lab_bundle.json` |
| Dashboard | `static/` |
| Sizing parser (vibe20 subset) | `src/vibe26/sizing.py` |

## Tests (CI without EnergyPlus)

```bash
python -m pytest
python -m ruff check src tests
```

## Reuse map

- **vibe20** — `5ZoneAirCooled.idf`, sizing inventory patterns  
- **vibe21** — native EnergyPlus runner pattern  
- **vibe24** — FastAPI static dashboard + BACnet commandable pattern  
- **lessons/grid_search** — `eplus_lab.py` run metrics helpers (conceptual)  
- **agentic_ai/skills/energyplus-*** — engineering guardrails in docs  

## Screenshots

![Dashboard schematic](docs/screenshots/dashboard_schematic.png)

![Fan operating point chart](docs/screenshots/fan_curve.png)