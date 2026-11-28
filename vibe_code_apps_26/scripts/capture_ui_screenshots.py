#!/usr/bin/env python3
"""Capture split airside/waterside sim screenshots and short demo clips."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "screenshots"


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


def _tick(base: str, n: int = 8) -> None:
    import urllib.request

    req = urllib.request.Request(f"{base}/api/airside/tick?steps={n}", method="POST")
    urllib.request.urlopen(req, timeout=30)


def record_domain_clip(browser, base: str, route: str, dest_stem: str, *, theme: str = "light") -> Path:
    from playwright.sync_api import sync_playwright  # noqa: F401

    clip_dir = DOCS / "_clips"
    clip_dir.mkdir(parents=True, exist_ok=True)
    context = browser.new_context(
        viewport={"width": 1280, "height": 800},
        record_video_dir=str(clip_dir),
        record_video_size={"width": 1280, "height": 800},
    )
    page = context.new_page()
    page.goto(base + route)
    page.evaluate("(t) => { document.documentElement.dataset.theme = t; }", theme)
    page.wait_for_function("() => window.VIBE26_READY === true", timeout=25_000)
    slider = "#ctl-fan" if "air" in route else "#ctl-pump"
    for pct in (30, 55, 80, 45, 65):
        page.locator(slider).fill(str(pct))
        page.wait_for_timeout(350)
        _tick(base, 6)
        page.wait_for_timeout(250)
    page.close()
    context.close()
    webm = next(clip_dir.glob("*.webm"), None)
    out = DOCS / f"{dest_stem}.webm"
    if webm:
        shutil.move(webm, out)
    for leftover in clip_dir.glob("*"):
        leftover.unlink(missing_ok=True)
    try:
        clip_dir.rmdir()
    except OSError:
        pass
    return out


def run_capture(base: str, *, headless: bool = True) -> list[Path]:
    DOCS.mkdir(parents=True, exist_ok=True)
    from playwright.sync_api import sync_playwright

    written: list[Path] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)

        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(base + "/")
        assert "Airside simulator" in page.content()
        written.append(DOCS / "acme_tb_hub.png")
        page.screenshot(path=str(written[-1]), full_page=True)
        print(f"wrote {written[-1]}")

        for route, stem, panel in (
            ("/airside", "acme_airside", ".schem-card"),
            ("/waterside", "acme_waterside", ".schem-card"),
        ):
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(base + route)
            page.wait_for_function("() => window.VIBE26_READY === true", timeout=25_000)
            for _ in range(8):
                _tick(base)
                time.sleep(0.15)
            page.locator("#btn-run-tests").click()
            page.wait_for_function(
                "() => (document.getElementById('test-console')?.textContent || '').includes('Suite')",
                timeout=15_000,
            )
            for theme in ("light", "dark"):
                page.evaluate(
                    """(theme) => { document.documentElement.dataset.theme = theme; }""",
                    theme,
                )
                page.wait_for_timeout(200)
                path = DOCS / f"{stem}_full_{theme}.png"
                page.screenshot(path=str(path), full_page=True)
                written.append(path)
                print(f"wrote {path}")
                path2 = DOCS / f"{stem}_schematic_{theme}.png"
                page.locator(panel).screenshot(path=str(path2))
                written.append(path2)
                print(f"wrote {path2}")
                if theme == "light":
                    legacy = DOCS / f"{stem}_schematic.png"
                    page.locator(panel).screenshot(path=str(legacy))
                    written.append(legacy)
                    print(f"wrote {legacy}")
            page.close()

        for route, stem in (("/airside", "acme_airside_anim"), ("/waterside", "acme_waterside_anim")):
            for theme in ("light", "dark"):
                clip = record_domain_clip(browser, base, route, f"{stem}_{theme}", theme=theme)
                if clip.is_file():
                    written.append(clip)
                    print(f"wrote {clip}")
            clip = record_domain_clip(browser, base, route, stem, theme="light")
            if clip.is_file():
                written.append(clip)
                print(f"wrote {clip}")

        browser.close()
    return written


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8026)
    parser.add_argument("--bundle", default=str(ROOT / "fixtures" / "lab_bundle.json"))
    parser.add_argument("--no-server", action="store_true")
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