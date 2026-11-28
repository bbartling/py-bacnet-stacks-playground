# AGENTS.md — Vibe 26 RDF EnergyPlus lab

## Mission

Map RDF equipment/points → conceptual VAV EnergyPlus screen → export curves + RDF-mapped timeseries → replay dashboard + FDD rules + optional BACnet.

## Hard rules

1. **Prototype honesty** — EnergyPlus geometry may use zone surrogates; RDF describes the **ACME Building** (~34,000 ft², CZ6A) placeholder only.
2. **SI in data** — imperial is display-only in the UI.
3. **No CDN in dashboard** — CSP-safe `static/` assets only.
4. **CI runs without EnergyPlus** — use `fixtures/lab_bundle.json`.
5. **No site-specific names** in samples or defaults.

## Commands

```bash
pip install -e ".[dev]"
python -m vibe26.cli lab fixture
vibe26 serve
python -m pytest
```