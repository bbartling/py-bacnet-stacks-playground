#!/usr/bin/env python3
"""Capture live Ops Lab screenshots via Playwright (headless Chromium)."""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = Path("/opt/cursor/artifacts")
DOCS = ROOT / "docs" / "screenshots"


def _post(url: str) -> None:
    import urllib.request

    req = urllib.request.Request(url, method="POST", headers={"Content-Type": "application/json"}, data=b"{}")
    urllib.request.urlopen(req, timeout=30)


def _wait_http(url: str, timeout: float = 30.0) -> None:
    import urllib.error
    import urllib.request

    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError):
            time.sleep(0.4)
    raise RuntimeError(f"server not ready: {url}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8026)
    parser.add_argument("--bundle", default=str(ROOT / "fixtures" / "lab_bundle.json"))
    args = parser.parse_args()
    base = f"http://{args.host}:{args.port}"

    DOCS.mkdir(parents=True, exist_ok=True)
    ARTIFACTS.mkdir(parents=True, exist_ok=True)

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "vibe26.cli",
            "serve",
            "--host",
            args.host,
            "--port",
            str(args.port),
            "--bundle",
            args.bundle,
        ],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_http(base + "/")
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            page.goto(base + "/")
            page.wait_for_timeout(800)
            page.click("#btn-1x")
            page.wait_for_timeout(1000)

            named = [
                ("acme_simulator_hw_loop", "simulator", None),
                ("acme_curves_fan_pump", "simulator", None),
                ("acme_functional_recirc", "hooks", "recirc"),
                ("acme_functional_max_cool", "hooks", "max_cool"),
                ("acme_max_cool_fan_operating_point", "simulator", "max_cool_sim"),
            ]

            for fname, tab, action in named:
                if action == "recirc":
                    page.goto(base + "/?tab=hooks")
                    page.wait_for_timeout(700)
                    page.evaluate("""async () => {
                      const ev = await fetch('/api/functional/recirc', {method:'POST'}).then(r => r.json());
                      const b = ev.recirc;
                      const lines = [`${b.passed ? 'PASS' : 'FAIL'} ${b.test_id}: ${b.summary}`];
                      (b.hooks||[]).forEach(h => lines.push(`  ${h.passed ? 'PASS' : 'FAIL'} ${h.hook_id}: ${h.detail}`));
                      document.getElementById('hook-console').textContent = lines.join('\\n');
                    }""")
                    page.wait_for_timeout(400)
                elif action == "max_cool":
                    page.goto(base + "/?tab=hooks")
                    page.wait_for_timeout(700)
                    page.evaluate("""async () => {
                      await fetch('/api/functional/recirc', {method:'POST'});
                      const ev = await fetch('/api/functional/max-cool', {method:'POST'}).then(r => r.json());
                      const b = ev.max_cool;
                      const lines = [`${b.passed ? 'PASS' : 'FAIL'} ${b.test_id}: ${b.summary}`];
                      (b.hooks||[]).forEach(h => lines.push(`  ${h.passed ? 'PASS' : 'FAIL'} ${h.hook_id}: ${h.detail}`));
                      if (b.skipped?.length) lines.push(`  skipped: ${b.skipped.join(', ')}`);
                      const f = b.fan_operating_point;
                      if (f) lines.push(`  fan OP: ${f.flow_m3s?.toFixed(3)} m³/s @ ${f.pressure_pa?.toFixed(0)} Pa`);
                      document.getElementById('hook-console').textContent = lines.join('\\n');
                    }""")
                    page.wait_for_timeout(400)
                elif action == "max_cool_sim":
                    page.evaluate("() => fetch('/api/functional/run', {method:'POST'})")
                    page.goto(base + "/")
                    page.wait_for_timeout(1200)
                else:
                    page.locator(f'.tab[data-tab="{tab}"]').click()
                    page.wait_for_selector(f"#pane-{tab}.active", timeout=8000)
                    page.wait_for_timeout(300)
                path = DOCS / f"{fname}.png"
                page.screenshot(path=str(path), full_page=tab == "hooks")
                (ARTIFACTS / path.name).write_bytes(path.read_bytes())
                print(f"wrote {path}")

            page_errors: list[str] = []
            page.on("pageerror", lambda e: page_errors.append(str(e)))
            browser.close()
            if page_errors:
                print("page errors:", *page_errors, sep="\n", file=sys.stderr)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())