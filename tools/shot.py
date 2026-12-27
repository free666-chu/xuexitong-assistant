from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

target = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2]).resolve()
width = int(sys.argv[3]) if len(sys.argv) > 3 else 1280
height = int(sys.argv[4]) if len(sys.argv) > 4 else 960
scale = float(sys.argv[5]) if len(sys.argv) > 5 else 1.5

with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge", headless=True)
    page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=scale, is_mobile=width < 600, has_touch=width < 600)
    page.goto(target.as_uri())
    page.wait_for_timeout(1200)
    page.screenshot(path=str(out), full_page=True)
    print("saved", out, f"{width}x{height}")
    browser.close()
