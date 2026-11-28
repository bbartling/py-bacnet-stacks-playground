"""Playwright gate: split airside/waterside simulators."""

from __future__ import annotations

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


@pytest.mark.skipif(
    __import__("importlib").util.find_spec("playwright") is None,
    reason="playwright not installed",
)
def test_hub_and_domain_sims_live(live_server: str) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(live_server)
        assert "Airside simulator" in page.content()
        assert "Waterside simulator" in page.content()

        for path, prov_id in (("/airside", "prov-label"), ("/waterside", "prov-label")):
            page.goto(live_server.rstrip("/") + path)
            page.wait_for_function("() => window.VIBE26_READY === true", timeout=25_000)
            prov = page.locator(f"#{prov_id}").inner_text()
            assert "EnergyPlus" in prov or "ACME" in prov
            assert page.locator("#schem-svg .schem-node").count() >= 5
            page.locator("#btn-run-tests").click()
            page.wait_for_function(
                "() => (document.getElementById('test-console')?.textContent || '').includes('Suite')",
                timeout=15_000,
            )
            report = page.locator("#test-console").inner_text()
            assert "Suite:" in report
        browser.close()