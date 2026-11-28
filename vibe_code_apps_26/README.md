# Vibe 26 — ACME Building functional test lab

Self-contained **ACME Building** simulator: a Brick / Haystack-tagged **RDF** model tied to an **EnergyPlus** VAV office run, with **fan curves**, **RDF-mapped minute timeseries**, and a **CSP-safe** web dashboard for functional testing (NF-style hooks, FDD rule prototyping, optional **BACpypes3** replay points).

The **ACME Building** is the public placeholder name only (~34,000 ft², two-story, ASHRAE CZ6A): one rooftop DX + gas RTU-VAV with ERV/economizer/VFD, hydronic reheat, and ~36 VAV terminals. EnergyPlus replay targets Alfalfa `office_2story_cz6a` when available; no real organization, address, or site identity appears in the repo.

## Quick start (local)

```bash
cd vibe_code_apps_26
pip install -e ".[dev]"
python -m vibe26.cli lab fixture --out fixtures/lab_bundle.json
vibe26 serve --port 8026
```

Open http://127.0.0.1:8026/

**Ops Lab UI:** tabbed simulator (P&amp;ID with **HW boiler/pump loop**, VAV grid, fan + **pump curves** with live operating points), Operator HMI, **Fault Lab**, **Commissioning**, **Missions**, **Hook validation** with **ahu.recirc** and **vav.max_cool** functional-test sequences (1-minute SI replay, no supply airflow station), session log export.

![ACME schematic with HW loop](docs/screenshots/acme_simulator_hw_loop.png)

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

## Open-FDD data model (release/5.0.22)

Point **roles**, RDF `ex:ofddRole` tags, lab replay keys, and NF-style hook reads use the same identifiers as [bbartling/open-fdd](https://github.com/bbartling/open-fdd) branch `release/5.0.22`:

- `roles/openfdd-roles.json` — canonical role ids and SI units (`src/vibe26/openfdd_roles.py`)
- `sql/fdd/registry.yaml` + `sql/fdd/tuning_catalog.json` — rule input roles (lab FDD helpers mirror these names)
- `shared/rule-tuning.js` — tuning keys referenced by bundled rule ids
- Sample TTL uses `local:ofddRole` in Open-FDD’s `example_building.ttl` pattern; this lab uses `ex:ofddRole` on each `s223:Point` / sensor individual

**223P vs Haystack:** ASHRAE 223P individuals and relationships are used where Open-FDD already exports them (`ashrae223_role` on Alfalfa points). Where the s223 export is still incomplete, the TTL keeps Haystack-style markers and the simulator exposes Open-FDD Haystack-backed role ids instead.

### 223P / role gaps in this lab

| Topic | Behavior in Vibe 26 |
| --- | --- |
| Terminal reheat valve | `terminal_unit_heating_valve_position_command` from Haystack markers; full s223 terminal valve individual pending in Open-FDD site export |
| Outdoor air damper | `outdoor_air_intake_damper_position` (%), derived from economizer fraction — not a native Alfalfa SQL column |
| Occupancy | `occupancy_status` not in the EnergyPlus replay slice; defaults to occupied unless injected for functional tests |
| Supply fan command | Replay stores normalized `supply_fan_command` (0–1); some Open-FDD registry notes use 0–100 for damper commands |

## What ships

| Piece | Path |
| --- | --- |
| Sample RDF (ACME Building, ~34k ft² CZ6A) | `assets/office_generic_sample.ttl` |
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