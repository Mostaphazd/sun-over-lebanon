"""Start the dashboard, open it in headless Chromium, take screenshots at two demands.

Needs:  pip install playwright  and  playwright install chromium   (not in requirements.txt:
only used to make the README/report screenshots).
Run:    python scripts/screenshot_dashboard.py
Writes docs/img/dashboard_15.png, docs/img/dashboard_20.png and prints the headline
numbers read from the page, so you can see the callback change them.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__import__("os").getenv("SOL_IMG_DIR", ROOT / "docs" / "img"))
URL = "http://127.0.0.1:8050"


def headline(page) -> dict:
    return {k: page.inner_text(f"#{k}") for k in ("k-mean", "k-pct", "k-year", "k-cov")}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    server = subprocess.Popen([sys.executable, str(ROOT / "dashboard" / "app.py")], cwd=ROOT)
    try:
        time.sleep(6)
        with sync_playwright() as p:
            # CHROME_PATH lets you point at an installed Chrome if "playwright install" is not possible
            exe = __import__("os").getenv("CHROME_PATH")
            browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
            page = browser.new_page(viewport={"width": 1360, "height": 900}, device_scale_factor=2)
            page.goto(URL, wait_until="networkidle")
            page.wait_for_selector("#g-heat .main-svg")
            time.sleep(2)
            first = headline(page)
            page.screenshot(path=str(OUT / "dashboard_15.png"), full_page=True)
            # type 20 into the demand box next to the slider (Dash 4 slider input)
            box = page.locator("#demand input[type=number]")
            box.fill("20")
            box.press("Tab")        # the value is committed when the box loses focus
            page.wait_for_function("(old) => document.querySelector('#k-pct').innerText !== old",
                                   arg=first["k-pct"], timeout=15000)
            time.sleep(2)
            second = headline(page)
            page.screenshot(path=str(OUT / "dashboard_20.png"), full_page=True)
            browser.close()
        print("demand 15:", first)
        print("demand 20:", second)
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
