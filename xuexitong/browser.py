from __future__ import annotations

import sys
import time
from typing import Optional

from playwright.sync_api import BrowserContext, Page, sync_playwright

from . import config


def log(msg: str) -> None:
    print(f"[学习通] {msg}", file=sys.stderr, flush=True)


class Session:
    def __init__(self, pw, context: BrowserContext, page: Page, headless: bool):
        self._pw = pw
        self.context = context
        self.page = page
        self.headless = headless

    def new_page(self) -> Page:
        page = self.context.new_page()
        page.set_default_timeout(20000)
        return page

    def close(self) -> None:
        try:
            self.context.close()
        except Exception:
            pass
        try:
            self._pw.stop()
        except Exception:
            pass

    def __enter__(self) -> "Session":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def _launch(pw, headless: bool) -> tuple[BrowserContext, Page]:
    context = pw.chromium.launch_persistent_context(
        user_data_dir=str(config.PROFILE_DIR),
        channel="msedge",
        headless=headless,
        viewport={"width": 1500, "height": 950},
        locale="zh-CN",
        timezone_id="Asia/Shanghai",
        args=["--disable-blink-features=AutomationControlled"],
        ignore_default_args=["--enable-automation"],
    )
    context.set_default_timeout(20000)
    page = context.pages[0] if context.pages else context.new_page()
    return context, page


def has_login_cookie(context: BrowserContext) -> bool:
    try:
        cookies = context.cookies()
    except Exception:
        return False
    for c in cookies:
        if c.get("name") == "_uid" and str(c.get("value") or "").strip() not in ("", "0"):
            return True
    return False


def _wait_login(context: BrowserContext, page: Page, timeout: int) -> bool:
    log(
        "\n"
        "==========================================================\n"
        "  需要登录一次（只会问这一次，之后会记住登录状态）\n"
        "  浏览器窗口已打开：https://v8.chaoxing.com/\n"
        "  方式一：学习通 App「扫一扫」左下角二维码\n"
        "  方式二：账号（手机号）+ 密码登录\n"
        "  登录成功后请不要关闭窗口，程序会自动继续抓取\n"
        "==========================================================\n"
        f"  等待登录（最长 {timeout} 秒）……"
    )
    deadline = time.time() + timeout
    while time.time() < deadline:
        if has_login_cookie(context):
            log("检测到登录状态")
            return True
        try:
            page.wait_for_timeout(1500)
        except Exception:
            time.sleep(1.5)
    return False


def enter_space(page: Page) -> None:
    """点击『点击这里进入个人空间』进入 i.chaoxing.com 个人空间。"""
    clicked = False
    for text in ("点击这里进入个人空间", "进入个人空间"):
        try:
            locator = page.get_by_text(text, exact=False).first
            if locator.count() and locator.is_visible():
                try:
                    with page.context.expect_page(timeout=8000) as new_page_info:
                        locator.click()
                    new_page = new_page_info.value
                    new_page.wait_for_load_state("domcontentloaded")
                    return new_page
                except Exception:
                    locator.click()
                    clicked = True
                    break
        except Exception:
            continue

    if clicked:
        page.wait_for_load_state("domcontentloaded")
        return page

    page.goto(config.SPACE_URL, wait_until="domcontentloaded")
    return page


def ensure_session(force_headed: bool = False, login_timeout: Optional[int] = None) -> Session:
    """获取一个已登录的浏览器会话（持久化配置，登录态可复用）。"""
    login_timeout = config.LOGIN_TIMEOUT if login_timeout is None else login_timeout
    pw = sync_playwright().start()

    headless = config.HEADLESS and not force_headed
    context, page = _launch(pw, headless)

    if has_login_cookie(context):
        log("复用已保存的登录状态（静默模式）")
        return Session(pw, context, page, headless)

    if headless:
        context.close()
        context, page = _launch(pw, False)
        headless = False
        log("未检测到登录状态，已打开浏览器窗口")

    page.goto(config.V8_URL, wait_until="domcontentloaded")
    try:
        page.wait_for_timeout(1200)
    except Exception:
        pass

    if not has_login_cookie(context):
        if not _wait_login(context, page, login_timeout):
            context.close()
            pw.stop()
            raise TimeoutError(f"{login_timeout} 秒内未完成登录，请重新运行后尽快登录")

    try:
        if "v8.chaoxing.com" not in page.url:
            page.goto(config.V8_URL, wait_until="domcontentloaded")
            page.wait_for_timeout(1800)
    except Exception:
        pass

    page = enter_space(page)
    page.wait_for_load_state("domcontentloaded")
    return Session(pw, context, page, headless=headless)