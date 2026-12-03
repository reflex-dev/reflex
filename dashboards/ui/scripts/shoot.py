"""Screenshot every page and collect console errors and warnings.

Run from dashboards/ui while the app runs: ``uv run python scripts/shoot.py [base_url]``.
"""

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"
OUT = Path(__file__).parent.parent / "screenshots"
PAGES = {
    "overview": "/",
    "orders": "/orders",
    "customers": "/customers",
    "settings": "/settings",
}


def settle(page) -> None:
    """Wait until the app is connected and charts have drawn.

    Args:
        page: The Playwright page.
    """
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1200)


def main() -> None:
    """Take the screenshots and print the console log as JSON."""
    OUT.mkdir(exist_ok=True)
    console: dict[str, list[str]] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
        for scheme in ("light", "dark"):
            for width, height in ((1440, 900), (375, 812)):
                ctx = browser.new_context(
                    viewport={"width": width, "height": height},
                    device_scale_factor=1,
                    color_scheme=scheme,
                )
                page = ctx.new_page()
                for name, route in PAGES.items():
                    if (
                        width == 375
                        and name in ("customers", "settings")
                        and scheme == "dark"
                    ):
                        continue
                    log = console.setdefault(name, [])
                    handler = lambda msg, log=log: (
                        log.append(f"{msg.type}: {msg.text}")
                        if msg.type in ("error", "warning")
                        else None
                    )
                    page.on("console", handler)
                    page.on(
                        "pageerror",
                        lambda exc, log=log: log.append(f"pageerror: {exc}"),
                    )
                    page.goto(BASE + route)
                    settle(page)
                    page.screenshot(
                        path=OUT / f"{name}-{width}-{scheme}.png", full_page=True
                    )
                    page.remove_listener("console", handler)
                    if width == 1440 and name == "orders":
                        page.get_by_role("button", name="New order").click()
                        page.wait_for_timeout(500)
                        page.screenshot(
                            path=OUT / f"orders-new-order-dialog-{scheme}.png"
                        )
                        page.keyboard.press("Escape")
                        page.wait_for_timeout(400)
                    if width == 1440 and name == "overview":
                        page.get_by_role(
                            "button", name="Account menu for Jordan Lee"
                        ).click()
                        page.wait_for_timeout(400)
                        page.screenshot(path=OUT / f"user-menu-open-{scheme}.png")
                        page.keyboard.press("Escape")
                    if width == 375 and name == "overview" and scheme == "light":
                        page.get_by_role("button", name="Open navigation").click()
                        page.wait_for_timeout(600)
                        page.screenshot(path=OUT / "nav-drawer-375-light.png")
                        page.keyboard.press("Escape")
                ctx.close()
        browser.close()
    print(json.dumps(console, indent=2))


if __name__ == "__main__":
    main()
