"""Screenshot every page and collect console messages with Playwright.

Usage: uv run python scripts/shoot.py [base_url] [out_dir]
"""

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"
OUT = Path(
    sys.argv[2] if len(sys.argv) > 2 else Path(__file__).parent.parent / "screenshots"
)
PAGES = {
    "overview": "/",
    "orders": "/orders",
    "customers": "/customers",
    "settings": "/settings",
}


def wait_ready(page):
    """Wait for the app to hydrate and the state to arrive.

    Args:
        page: The page.
    """
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1200)


def main():
    """Take the screenshots and print console messages as JSON."""
    OUT.mkdir(parents=True, exist_ok=True)
    console: dict[str, list[dict]] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
        for scheme in ("light", "dark"):
            ctx = browser.new_context(
                viewport={"width": 1440, "height": 900},
                device_scale_factor=1,
                color_scheme=scheme,
            )
            for name, path in PAGES.items():
                page = ctx.new_page()
                msgs = console.setdefault(name, [])
                page.on(
                    "console",
                    lambda m, msgs=msgs, scheme=scheme: (
                        msgs.append({"scheme": scheme, "type": m.type, "text": m.text})
                        if m.type in ("error", "warning")
                        else None
                    ),
                )
                page.on(
                    "pageerror",
                    lambda e, msgs=msgs: msgs.append({
                        "type": "pageerror",
                        "text": str(e),
                    }),
                )
                page.goto(BASE + path)
                wait_ready(page)
                page.screenshot(path=OUT / f"{name}-1440-{scheme}.png", full_page=True)
                if name == "orders" and scheme == "light":
                    page.get_by_role("button", name="New order").click()
                    page.wait_for_timeout(600)
                    page.screenshot(path=OUT / "orders-new-order-dialog-1440-light.png")
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(400)
                if name == "overview" and scheme == "light":
                    page.get_by_role(
                        "button", name="Account menu for Jordan Rivera"
                    ).click()
                    page.wait_for_timeout(500)
                    page.screenshot(path=OUT / "user-menu-1440-light.png")
                    page.keyboard.press("Escape")
                page.close()
            ctx.close()
        ctx = browser.new_context(
            viewport={"width": 375, "height": 812},
            device_scale_factor=1,
            color_scheme="light",
        )
        for name in ("overview", "orders"):
            page = ctx.new_page()
            page.goto(BASE + PAGES[name])
            wait_ready(page)
            page.screenshot(path=OUT / f"{name}-375-light.png", full_page=True)
            if name == "overview":
                page.get_by_role("button", name="Open navigation").click()
                page.wait_for_timeout(700)
                page.screenshot(path=OUT / "nav-drawer-375-light.png")
            page.close()
        browser.close()
    print(json.dumps(console, indent=2))


if __name__ == "__main__":
    main()
