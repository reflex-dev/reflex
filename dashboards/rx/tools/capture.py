"""Screenshot every page and collect browser console messages.

Usage: uv run python tools/capture.py [base_url] [--only-console]
"""

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = next((a for a in sys.argv[1:] if a.startswith("http")), "http://localhost:3000")
ONLY_CONSOLE = "--only-console" in sys.argv
OUT = Path(__file__).resolve().parent.parent / "screenshots"
PAGES = {
    "overview": "/",
    "orders": "/orders",
    "customers": "/customers",
    "settings": "/settings",
}


def _wait(page) -> None:
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1200)


def main() -> None:
    """Capture screenshots and console output."""
    OUT.mkdir(exist_ok=True)
    console: dict[str, list[str]] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")

        def new_page(width: int, height: int, scheme: str):
            ctx = browser.new_context(
                viewport={"width": width, "height": height},
                device_scale_factor=1,
                color_scheme=scheme,
            )
            page = ctx.new_page()
            return ctx, page

        for scheme in ["light", "dark"]:
            for name, route in PAGES.items():
                ctx, page = new_page(1440, 900, scheme)
                messages = console.setdefault(name, [])
                page.on(
                    "console",
                    lambda m, messages=messages: (
                        m.type in {"error", "warning"}
                        and messages.append(f"{m.type}: {m.text}")
                    ),
                )
                page.on(
                    "pageerror",
                    lambda e, messages=messages: messages.append(f"pageerror: {e}"),
                )
                page.goto(BASE + route)
                _wait(page)
                if not ONLY_CONSOLE:
                    page.screenshot(
                        path=OUT / f"{name}-1440-{scheme}.png", full_page=True
                    )
                if name == "orders" and scheme == "light":
                    page.get_by_role("button", name="New order").click()
                    page.wait_for_timeout(500)
                    if not ONLY_CONSOLE:
                        page.screenshot(
                            path=OUT / "orders-new-order-dialog-1440-light.png"
                        )
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(300)
                    page.get_by_role("button", name="Actions for order NW-1250").click()
                    page.wait_for_timeout(300)
                    page.keyboard.press("Escape")
                if name == "overview" and scheme == "light":
                    page.get_by_role("button", name="Open user menu").click()
                    page.wait_for_timeout(500)
                    if not ONLY_CONSOLE:
                        page.screenshot(path=OUT / "user-menu-1440-light.png")
                    page.keyboard.press("Escape")
                    page.get_by_role("radio", name="90 days").click()
                    page.wait_for_timeout(500)
                ctx.close()
        if not ONLY_CONSOLE:
            for name in ["overview", "orders"]:
                ctx, page = new_page(375, 812, "light")
                page.goto(BASE + PAGES[name])
                _wait(page)
                page.screenshot(path=OUT / f"{name}-375-light.png", full_page=True)
                if name == "overview":
                    page.get_by_role("button", name="Open navigation").click()
                    page.wait_for_timeout(700)
                    page.screenshot(path=OUT / "nav-drawer-375-light.png")
                ctx.close()
        browser.close()
    print(json.dumps(console, indent=2))


if __name__ == "__main__":
    main()
