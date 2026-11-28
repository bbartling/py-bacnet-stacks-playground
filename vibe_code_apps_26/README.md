# Vibe 26 — ACME Building functional-test lab

Prototype **test-and-balance (T&B)** lab for a fictional **ACME** two-story office: RDF building model, minute-scale replay, airside and waterside schematics, and hook-driven functional tests. Intended for porting to a **Normal Framework** functional-test plugin. No live building identity in the repo.

## Quick start

### Linux

```bash
cd vibe_code_apps_26
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -e ".[dev]"
python -m playwright install chromium
vibe26 serve --port 8026
```

Open `http://127.0.0.1:8026/`.

### Windows (PowerShell)

Recommended: **Python 3.14** (`py -3.14`). Supported interpreters are **3.10–3.14**.

```powershell
cd vibe_code_apps_26
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -U pip
pip install -e ".[dev]"
python -m playwright install chromium
vibe26 serve --port 8026
```

Open `http://127.0.0.1:8026/`.

### Docker

```bash
cd vibe_code_apps_26
docker build -t vibe26-lab .
docker run --rm -p 8026:8026 vibe26-lab
```

No network download and no EnergyPlus install are required for the default dashboard; replay and curves ship in `fixtures/lab_bundle.json`.

### Tests

Supported locally and in CI: **Python 3.10–3.14** (not 3.15).

```bash
python -m pytest
python -m ruff check src tests
```

## How it works

1. **Model** — `model/acme_building.ttl` describes the ACME RTU-VAV plant in Brick / Haystack tags. Each point carries an **Open-FDD role** (`ex:ofddRole`); where 223P export is incomplete, Haystack markers hold the same role ids.
2. **Topology** — `topology.py` lays out airside ducts and waterside pipes on an 8px grid from the bundle’s VAV zones and equipment roles.
3. **Schematic** — the SVG dashboard maps roles to **value badges** on equipment (fan VFD, zone Q/ZT, reheat V, pump dP, etc.).
4. **Replay** — `fixtures/lab_bundle.json` bundles the RDF tree, fan/pump curves, and 1440-minute series. EnergyPlus-derived design and scenario CSVs live under `fixtures/acme_office_cz6a/` (offline replay only).
5. **T&B suites** — **Airside** and **waterside** functional-test pages run scripted checks (particles on pipes, badge layout, orthogonal edges, domain step responses). Use **Run tests** on each simulator page or pytest.

Optional: rebuild the committed bundle from fixtures with `python scripts/build_acme_lab_bundle.py`.

### EnergyPlus re-simulation (optional)

Default weather is the bundled `assets/weather/generic_tmy_slice.epw` (two 24 h slices on **2020-01-03** and **2020-07-15**; the generated IDF run period matches **Jan 3**). Point at a full TMY with:

```bash
export VIBE26_EPW=/path/to/full.epw   # Linux/macOS
vibe26 lab run --out .artifacts/vibe26_lab
```

```powershell
$env:ENERGYPLUS_EXE = "C:\EnergyPlusV26-1-0\energyplus.exe"
# optional: $env:VIBE26_EPW = "C:\path\to\weather.epw"
vibe26 lab run --out .artifacts\vibe26_lab
```

Discovery order: `ENERGYPLUS_EXE` / `ENERGYPLUS_ROOT`, then `energyplus` on `PATH`, then newest install under `C:\EnergyPlusV*\` (Windows), `/usr/local/EnergyPlus-*`, or `/Applications/EnergyPlus*`. The CLI prints `"ok": false` when EnergyPlus runs and exits non-zero.

## Point it at another building

1. Copy `model/acme_building.ttl` (or add a new TTL) with your equipment, zones, `ex:ofddRole`, and EnergyPlus key/variable tags where replay mapping is needed.
2. Refresh or hand-edit `fixtures/lab_bundle.json` (`equipment_tree`, `timeseries.series`, `curves`) — or run `build_lab_bundle` / import helpers after an EnergyPlus run.
3. Start the server with `vibe26 serve --bundle path/to/lab_bundle.json`.
4. Adjust `topology.py` zone columns or equipment nodes if the schematic layout should change.

## Layout

| Path | Purpose |
| --- | --- |
| `model/acme_building.ttl` | ACME Brick/Haystack model + Open-FDD roles |
| `fixtures/lab_bundle.json` | Offline replay bundle (CI + default serve) |
| `fixtures/acme_office_cz6a/` | EnergyPlus-derived design values and scenario CSVs |
| `src/vibe26/` | RDF loader, sim engine, topology, API, T&B suites |
| `static/` | CSP-safe dashboard (hub, airside, waterside, curves) |
| `docs/screenshots/` | Captured UI reference images |
| `scripts/build_acme_lab_bundle.py` | Rebuild `lab_bundle.json` from committed fixtures |

## Screenshots (light theme)

**Airside schematic**

![Airside schematic — light theme](docs/screenshots/acme_airside_schematic_light.png)

**Waterside schematic**

![Waterside schematic — light theme](docs/screenshots/acme_waterside_schematic_light.png)