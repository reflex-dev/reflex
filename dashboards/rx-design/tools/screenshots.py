"""Screenshot every page and collect console messages.

Run from dashboards/rx-design while `reflex run` (or a served export) is up:
    uv run python tools/screenshots.py [base_url]
"""

import json
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"
OUT = Path(__file__).parent.parent / "screenshots"
PAGES = {
    "overview": "/",
    "orders": "/orders",
    "customers": "/customers",
    "settings": "/settings",
}


def settle(page: Page):
    """Wait for the app to connect and render."""
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(900)


def main():
    """Take the screenshots."""
    OUT.mkdir(exist_ok=True)
    console = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
        for scheme in ("light", "dark"):
            ctx = browser.new_context(
                viewport={"width": 1440, "height": 900},
                device_scale_factor=1,
                color_scheme=scheme,
            )
            page = ctx.new_page()
            messages = []
            page.on(
                "console",
                lambda m, messages=messages: messages.append({
                    "type": m.type,
                    "text": m.text,
                    "url": page.url,
                }),
            )
            page.on(
                "pageerror",
                lambda e: messages.append({"type": "pageerror", "text": str(e)}),
            )
            for name, route in PAGES.items():
                page.goto(BASE + route)
                settle(page)
                page.screenshot(path=OUT / f"{name}-1440-{scheme}.png", full_page=True)
            # Dialog and menu.
            page.goto(BASE + "/orders")
            settle(page)
            page.get_by_role("button", name="New order").click()
            page.wait_for_timeout(400)
            page.get_by_role("button", name="Create order").click()
            page.wait_for_timeout(500)
            page.screenshot(path=OUT / f"orders-new-dialog-invalid-1440-{scheme}.png")
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            page.get_by_role("button", name="New order").click()
            page.wait_for_timeout(400)
            page.screenshot(path=OUT / f"orders-new-dialog-1440-{scheme}.png")
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            page.get_by_role("button", name="User menu for Mara Ellison").click()
            page.wait_for_timeout(400)
            page.screenshot(path=OUT / f"user-menu-1440-{scheme}.png")
            page.keyboard.press("Escape")
            page.get_by_role("button", name="Actions for order NW-1250").click()
            page.wait_for_timeout(300)
            page.screenshot(path=OUT / f"orders-row-menu-1440-{scheme}.png")
            page.keyboard.press("Escape")
            page.get_by_role("combobox", name="Filter by status").click()
            page.wait_for_timeout(300)
            page.screenshot(path=OUT / f"orders-status-select-1440-{scheme}.png")
            page.keyboard.press("Escape")
            page.goto(BASE + "/settings")
            settle(page)
            for tab in ("Notifications", "Appearance"):
                page.get_by_role("tab", name=tab).click()
                page.wait_for_timeout(300)
                page.screenshot(
                    path=OUT / f"settings-{tab.lower()}-1440-{scheme}.png",
                    full_page=True,
                )
            page.get_by_role("button", name="Save changes").click()
            page.wait_for_timeout(600)
            page.screenshot(path=OUT / f"settings-saved-toast-1440-{scheme}.png")
            console[scheme] = messages
            ctx.close()
        mobile = browser.new_context(
            viewport={"width": 375, "height": 812}, device_scale_factor=1
        )
        page = mobile.new_page()
        for name in ("overview", "orders"):
            page.goto(BASE + PAGES[name])
            settle(page)
            page.screenshot(path=OUT / f"{name}-375-light.png", full_page=True)
        page.get_by_role("button", name="Open navigation").click()
        page.wait_for_timeout(500)
        page.screenshot(path=OUT / "nav-sheet-375-light.png")
        tablet = browser.new_context(
            viewport={"width": 768, "height": 1024}, device_scale_factor=1
        )
        page = tablet.new_page()
        page.goto(BASE + "/")
        settle(page)
        page.screenshot(path=OUT / "overview-768-light.png", full_page=True)
        browser.close()
    print(json.dumps(console, indent=1))


main()
