"""Playwright gate: live values and RDF tree before screenshots ship."""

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
def test_ui_live_no_placeholders(live_server: str) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.goto(live_server)
        page.wait_for_function("() => window.VIBE26_READY === true", timeout=20_000)
        page.wait_for_function(
            f"""async () => {{
              for (let i = 0; i < 20; i++) {{
                await fetch('http://127.0.0.1:{PORT}/api/sim/tick?steps=8', {{method: 'POST'}});
                const s = await fetch('http://127.0.0.1:{PORT}/api/sim/state').then(r => r.json());
                if (s.points?.outdoor_air_intake_temperature != null) return true;
                await new Promise(r => setTimeout(r, 200));
              }}
              return false;
            }}""",
            timeout=20_000,
        )
        page.wait_for_function(
            """() => {
              const t = document.getElementById('pid-OA')?.textContent || '';
              return t.length > 2 && !t.includes('\\u2026') && !t.includes('—');
            }""",
            timeout=15_000,
        )
        for el_id in ("pid-OA", "pid-MAT", "pid-DAT", "pid-SAP", "pid-PUMP", "pid-BOILER"):
            text = page.evaluate(f"document.getElementById('{el_id}')?.textContent || ''")
            assert "—" not in text, f"{el_id} placeholder: {text!r}"
            assert "…" not in text, f"{el_id} loading: {text!r}"
        tree = page.locator("#tree-root").inner_text()
        assert "RTU" in tree or "AHU" in tree or "RoofTop" in tree
        assert "Boiler" in tree or "boiler" in tree.lower()
        assert "Pump" in tree or "pump" in tree.lower()
        browser.close()