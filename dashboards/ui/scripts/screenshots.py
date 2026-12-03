"""Take the screenshots of the dashboard and collect the console messages of each page."""

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"
OUT = Path(__file__).resolve().parent.parent / "screenshots"
PAGES = {
    "overview": "/",
    "orders": "/orders",
    "customers": "/customers",
    "settings": "/settings",
}


def open_page(browser, path, width, height, mode, log):
    """Open a page in a fresh context with the color mode set, and wait for it.

    Args:
        browser: The browser.
        path: The route.
        width: The viewport width.
        height: The viewport height.
        mode: "light" or "dark".
        log: Where console messages go.

    Returns:
        The page.
    """
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=1,
        color_scheme=mode,
    )
    ctx.add_init_script(
        f"localStorage.setItem('last_compiled_theme', 'system'); localStorage.setItem('theme', '{mode}')"
    )
    page = ctx.new_page()
    page.on(
        "console",
        lambda m: (
            m.type in ("error", "warning")
            and log.append({"page": path, "type": m.type, "text": m.text})
        ),
    )
    page.on(
        "pageerror",
        lambda e: log.append({"page": path, "type": "pageerror", "text": str(e)}),
    )
    page.goto(BASE + path, wait_until="networkidle")
    page.wait_for_timeout(1200)
    return page


def main():
    """Take every screenshot and write the console log."""
    OUT.mkdir(exist_ok=True)
    log: list[dict] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
        for name, path in PAGES.items():
            for mode in ("light", "dark"):
                page = open_page(browser, path, 1440, 900, mode, log)
                page.screenshot(path=OUT / f"{name}-1440-{mode}.png", full_page=True)
                page.context.close()
        for name in ("overview", "orders"):
            page = open_page(browser, PAGES[name], 375, 812, "light", log)
            page.screenshot(path=OUT / f"{name}-375-light.png", full_page=True)
            page.context.close()
        page = open_page(browser, "/", 768, 1024, "light", log)
        page.screenshot(path=OUT / "overview-768-light.png", full_page=True)
        page.context.close()

        page = open_page(browser, "/orders", 1440, 900, "light", log)
        page.get_by_role("button", name="New order").click()
        page.wait_for_timeout(600)
        page.get_by_role("button", name="Create order").click()
        page.wait_for_timeout(600)
        page.screenshot(path=OUT / "orders-new-order-dialog-1440-light.png")
        page.context.close()

        for tab in ("Notifications", "Appearance"):
            page = open_page(browser, "/settings", 1440, 900, "light", log)
            page.get_by_role("tab", name=tab).click()
            page.wait_for_timeout(400)
            page.screenshot(path=OUT / f"settings-{tab.lower()}-1440-light.png")
            page.context.close()

        page = open_page(browser, "/", 1440, 900, "light", log)
        page.get_by_role("button", name="Account menu").click()
        page.wait_for_timeout(600)
        page.screenshot(path=OUT / "user-menu-1440-light.png")
        page.context.close()

        page = open_page(browser, "/", 375, 812, "light", log)
        page.get_by_role("button", name="Open navigation").click()
        page.wait_for_timeout(800)
        page.screenshot(path=OUT / "nav-drawer-375-light.png")
        page.context.close()
        browser.close()
    (OUT.parent / "console.json").write_text(json.dumps(log, indent=2))
    print(json.dumps(log, indent=2))


if __name__ == "__main__":
    main()
