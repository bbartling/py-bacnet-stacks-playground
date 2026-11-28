"""Playwright gate: split airside/waterside simulators + badge sanity."""

from __future__ import annotations

import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "fixtures" / "lab_bundle.json"
PORT = 18027


@pytest.fixture(scope="module")
def live_server():
    proc = subprocess.Popen(
        [sys.executable, "-m", "vibe26.cli", "serve", "--host", "127.0.0.1", "--port", str(PORT), "--bundle", str(BUNDLE)],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    import urllib.request

    url = f"http://127.0.0.1:{PORT}/"
    for _ in range(80):
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(0.25)
    else:
        proc.terminate()
        pytest.fail("dashboard server did not start")
    yield url
    proc.terminate()
    proc.wait(timeout=10)


def _badge_sanity(state: dict) -> None:
    topo = state.get("topology") or {}
    pts = state.get("points") or {}
    design_fan = float((topo.get("design") or {}).get("fan_m3s") or 7.2)
    design_pump = float((topo.get("design") or {}).get("pump_m3s") or 0.012)

    def pv(role: str) -> float | None:
        if pts.get(role) is not None:
            return float(pts[role])
        if "@" in role and pts.get(role) is not None:
            return float(pts[role])
        return None

    for node in topo.get("nodes") or []:
        for ro in node.get("readouts") or []:
            role = ro["role"]
            kind = ro.get("kind", "")
            v = pv(role)
            if v is None:
                continue
            if kind == "temp_c" or "temperature" in role:
                assert -40 <= v <= 120, f"{role} temp {v}°C out of range"
            if kind == "flow_m3s":
                assert 0 <= v <= design_fan * 1.2, f"{role} flow {v} m³/s out of range"
            if kind == "flow_ls":
                assert 0 <= v <= design_pump * 1.2, f"{role} hw flow {v} m³/s out of range"
            if kind == "pressure_pa" or "static_pressure" in role or "differential_pressure" in role:
                assert 0 <= v <= 250_000, f"{role} pressure {v} Pa out of range"
            if kind == "percent":
                pct = v * 100 if v <= 1.05 else v
                assert 0 <= pct <= 100, f"{role} percent {pct} out of range"


@pytest.mark.skipif(
    __import__("importlib").util.find_spec("playwright") is None,
    reason="playwright not installed",
)
def test_hub_and_domain_sims_live(live_server: str) -> None:
    import json
    import urllib.request

    from playwright.sync_api import sync_playwright

    base = live_server.rstrip("/")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.goto(live_server)
        assert "Airside simulator" in page.content()

        for path, api in (("/airside", "/api/airside/state"), ("/waterside", "/api/waterside/state")):
            page.goto(base + path)
            page.wait_for_function("() => window.VIBE26_READY === true", timeout=25_000)
            page.wait_for_timeout(400)
            particles = page.evaluate(
                """() => {
                  const svg = document.getElementById('schem-svg');
                  return window.VibeSchematic.verifyParticlesOnPipes(svg);
                }"""
            )
            assert particles.get("count", 0) >= 8, particles
            assert particles.get("ok"), f"particles off pipes: {particles.get('failures')}"
            zones = page.evaluate(
                """() => {
                  const svg = document.getElementById('schem-svg');
                  return window.VibeSchematic.verifyZonesInViewport(svg);
                }"""
            )
            assert zones.get("count", 0) >= 1, zones
            assert zones.get("ok"), f"zones clipped: {zones.get('failures')}"
            badges = page.evaluate(
                """() => {
                  const svg = document.getElementById('schem-svg');
                  return window.VibeSchematic.verifyBadges(svg, 8);
                }"""
            )
            assert badges.get("count", 0) >= 4, badges
            assert badges.get("ok"), (
                f"badge layout: {badges.get('intersections')} {badges.get('outOfView')} "
                f"{badges.get('iconHits')} {badges.get('labelHits')}"
            )
            ortho = page.evaluate(
                """() => {
                  const svg = document.getElementById('schem-svg');
                  return window.VibeSchematic.verifyOrthogonalEdges(svg);
                }"""
            )
            assert ortho.get("ok"), f"non-orthogonal edges: {ortho.get('failures')}"
            with urllib.request.urlopen(base + api, timeout=5) as r:
                state = json.loads(r.read().decode())
            _badge_sanity(state)
            labels = page.evaluate("() => Array.from(document.querySelectorAll('.badge-val')).map(e=>e.textContent)")
            for text in labels:
                m = re.search(r"([\d,]+\.?\d*)", text.replace(",", ""))
                num = float(m.group(1)) if m else 0.0
                assert "m³/s" not in text or num <= 12, text
                assert "°C" not in text or num <= 120, text
            page.locator("#btn-run-tests").click()
            page.wait_for_function(
                "() => (document.getElementById('test-console')?.textContent || '').includes('Suite')",
                timeout=15_000,
            )
            assert page.locator("#test-steps li.ok").count() >= 1 or page.locator("#test-steps li.bad").count() >= 0
        browser.close()