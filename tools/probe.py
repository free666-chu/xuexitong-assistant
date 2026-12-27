from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.sync_api import sync_playwright  # noqa: E402

from xuexitong import config  # noqa: E402


def main() -> None:
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(config.PROFILE_DIR),
            channel="msedge",
            headless=True,
            viewport={"width": 1500, "height": 950},
            locale="zh-CN",
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(config.V8_URL, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(2500)
        print("URL:", page.url)
        print("TITLE:", page.title())
        body = page.inner_text("body")[:600].replace("\n", " | ")
        print("BODY:", body)
        names = [c["name"] for c in ctx.cookies()]
        print("COOKIES:", names)
        print("HAS_UID:", any(c["name"] == "_uid" for c in ctx.cookies()))
        page.screenshot(path=str(config.DEBUG_DIR / "probe_v8.png"))
        ctx.close()


if __name__ == "__main__":
    main()
