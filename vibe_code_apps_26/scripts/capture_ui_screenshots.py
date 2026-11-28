#!/usr/bin/env python3
"""Capture Ops Lab screenshots with live sim assertions (Playwright)."""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "screenshots"


def _post(url: str) -> None:
    import urllib.request

    req = urllib.request.Request(url, method="POST", headers={"Content-Type": "application/json"}, data=b"{}")
    urllib.request.urlopen(req, timeout=30)


def _wait_http(url: str, timeout: float = 45.0) -> None:
    import urllib.error
    import urllib.request

    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError):
            time.sleep(0.35)
    raise RuntimeError(f"server not ready: {url}")


def _text(el_id: str) -> str:
    return f"document.getElementById('{el_id}')?.textContent || ''"


def _assert_page_live(page) -> None:
    """Fail fast if placeholders or empty RDF tree."""
    page.wait_for_function(
        f"""async () => {{
          for (let i = 0; i < 24; i++) {{
            await fetch('/api/sim/tick?steps=5', {{method: 'POST'}});
            const s = await fetch('/api/sim/state').then(r => r.json());
            if (s.points?.outdoor_air_intake_temperature != null && s.points?.discharge_air_temperature != null) {{
              return true;
            }}
            await new Promise(r => setTimeout(r, 200));
          }}
          return false;
        }}""",
        timeout=25_000,
    )
    page.wait_for_function(
        """() => {
          const t = document.getElementById('pid-OA')?.textContent || '';
          return t.length > 2 && !t.includes('\\u2026') && !t.includes('—');
        }""",
        timeout=15_000,
    )
    oa = page.evaluate(_text("pid-OA"))
    assert "—" not in oa and "…" not in oa, f"pid-OA not live: {oa!r}"
    tree = page.locator("#tree-root").inner_text()
    assert len(tree.strip()) > 20, "equipment tree empty"
    assert "Building" in tree or "AHU" in tree or "VAV" in tree, f"tree unexpected: {tree[:80]!r}"


def run_capture(base: str, *, headless: bool = True) -> list[Path]:
    DOCS.mkdir(parents=True, exist_ok=True)
    from playwright.sync_api import sync_playwright

    written: list[Path] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(base + "/")
        page.wait_for_function("() => window.VIBE26_READY === true", timeout=25_000)
        for _ in range(6):
            _post(base + "/api/sim/tick?steps=10")
            time.sleep(0.12)
        page.evaluate("() => window.vibe26Refresh && window.vibe26Refresh()")
        page.wait_for_timeout(400)
        _assert_page_live(page)
        page.wait_for_timeout(600)

        shots: list[tuple[str, str]] = [
            ("acme_simulator_hw_loop", "#pid-svg"),
            ("acme_curves_fan_pump", "#curves-panel"),
            ("acme_functional_recirc", "#hooks-panel"),
            ("acme_functional_max_cool", "#hooks-panel"),
            ("acme_max_cool_fan_operating_point", "#fan-curve-card"),
            ("acme_simulator_full_page", "body"),
        ]

        for fname, selector in shots:
            if fname == "acme_functional_recirc":
                page.goto(base + "/?tab=hooks")
                page.wait_for_timeout(500)
                page.evaluate("""async () => {
                  const ev = await fetch('/api/functional/recirc', {method:'POST'}).then(r => r.json());
                  const b = ev.recirc;
                  document.getElementById('hook-console').textContent =
                    [`${b.passed ? 'PASS' : 'FAIL'} ${b.test_id}: ${b.summary}`]
                      .concat((b.hooks||[]).map(h => `  ${h.passed ? 'PASS' : 'FAIL'} ${h.hook_id}: ${h.detail}`))
                      .join('\\n');
                }""")
                page.wait_for_timeout(400)
            elif fname == "acme_functional_max_cool":
                page.goto(base + "/?tab=hooks")
                page.wait_for_timeout(400)
                page.evaluate("""async () => {
                  await fetch('/api/functional/recirc', {method:'POST'});
                  const ev = await fetch('/api/functional/max-cool', {method:'POST'}).then(r => r.json());
                  const b = ev.max_cool;
                  document.getElementById('hook-console').textContent =
                    [`${b.passed ? 'PASS' : 'FAIL'} ${b.test_id}: ${b.summary}`]
                      .concat((b.hooks||[]).map(h => `  ${h.passed ? 'PASS' : 'FAIL'} ${h.hook_id}: ${h.detail}`))
                      .join('\\n');
                }""")
                page.wait_for_timeout(400)
            elif fname == "acme_max_cool_fan_operating_point":
                page.evaluate("() => fetch('/api/functional/run', {method:'POST'})")
                page.goto(base + "/")
                page.wait_for_timeout(1200)
                _assert_page_live(page)
            elif fname == "acme_simulator_full_page":
                page.goto(base + "/")
                page.wait_for_timeout(800)
                page.locator("#sim-main-panel").scroll_into_view_if_needed()
                page.wait_for_timeout(300)

            path = DOCS / f"{fname}.png"
            if selector == "body":
                page.screenshot(path=str(path), full_page=True)
            else:
                page.locator(selector).screenshot(path=str(path))
            written.append(path)
            print(f"wrote {path}")

        browser.close()
    return written


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8026)
    parser.add_argument("--bundle", default=str(ROOT / "fixtures" / "lab_bundle.json"))
    parser.add_argument("--no-server", action="store_true", help="Assume server already running")
    args = parser.parse_args()
    base = f"http://{args.host}:{args.port}"

    proc = None
    if not args.no_server:
        proc = subprocess.Popen(
            [sys.executable, "-m", "vibe26.cli", "serve", "--host", args.host, "--port", str(args.port), "--bundle", args.bundle],
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    try:
        _wait_http(base + "/")
        run_capture(base)
    finally:
        if proc:
            proc.terminate()
            proc.wait(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())