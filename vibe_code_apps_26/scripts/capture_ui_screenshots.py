#!/usr/bin/env python3
"""Capture live Ops Lab tab screenshots via Playwright (headless Chromium)."""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = Path("/opt/cursor/artifacts")
DOCS = ROOT / "docs" / "screenshots"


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

        shots: list[tuple[str, str, str | None]] = [
            ("01-simulator", "simulator", None),
            ("02-operator-hmi", "hmi", None),
            ("03-fault-lab", "faults", "fan_vfd_fault"),
            ("04-commissioning", "commissioning", None),
            ("05-missions", "missions", None),
            ("06-hook-validation", "hooks", None),
            ("07-principles", "principles", None),
            ("08-performance", "performance", None),
        ]

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 920})
            page.goto(base + "/")
            page.wait_for_timeout(800)
            # Unpause sim for motion on schematic
            page.click("#btn-1x")
            page.wait_for_timeout(1200)

            for fname, tab, fault in shots:
                page.click(f'.tab[data-tab="{tab}"]')
                page.wait_for_timeout(400)
                if tab == "missions":
                    page.click("#btn-run-missions")
                    page.wait_for_timeout(600)
                if tab == "hooks":
                    page.click("#btn-run-hooks")
                    page.wait_for_timeout(500)
                if fault:
                    page.click(f'.tab[data-tab="faults"]')
                    page.wait_for_timeout(300)
                    page.locator(".fault-btn", has_text="Supply fan").first.click()
                    page.wait_for_timeout(900)
                    page.click(f'.tab[data-tab="{tab}"]')
                    page.wait_for_timeout(500)
                path = DOCS / f"{fname}.png"
                page.screenshot(path=str(path), full_page=True)
                (ARTIFACTS / path.name).write_bytes(path.read_bytes())
                print(f"wrote {path}")

            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            browser.close()
            if errs:
                print("page errors:", *errs, sep="\n", file=sys.stderr)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())