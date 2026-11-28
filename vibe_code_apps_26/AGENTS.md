# AGENTS.md — Vibe 26 RDF EnergyPlus lab

## Mission

Map `model/acme_building.ttl` → conceptual VAV EnergyPlus screen (optional) → `fixtures/lab_bundle.json` → replay dashboard + T&B suites + optional BACnet.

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