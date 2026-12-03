"""Screenshot every page in light and dark mode and collect console messages.

Run from dashboards/ui-design with the app running:
    uv run python scripts/shoot.py [base_url] [out_dir]
"""

import asyncio
import json
import sys
from pathlib import Path

from playwright.async_api import Page, async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "screenshots")
PAGES = {
    "overview": "/",
    "orders": "/orders",
    "customers": "/customers",
    "settings": "/settings",
}
IGNORED = ("[vite]", "Download the React DevTools", "Hey developer")


async def settle(page: Page) -> None:
    """Wait for the page to hydrate and its fonts to load.

    Args:
        page: The page.
    """
    await page.wait_for_load_state("networkidle")
    await page.evaluate("document.fonts.ready")
    await page.wait_for_timeout(600)


async def main() -> None:
    """Take the screenshots and write the console log."""
    OUT.mkdir(exist_ok=True)
    console: dict[str, list[str]] = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
        for scheme in ("light", "dark"):
            for width, height in ((1440, 900), (375, 812)):
                context = await browser.new_context(
                    viewport={"width": width, "height": height},
                    device_scale_factor=1,
                    color_scheme=scheme,
                )
                page = await context.new_page()
                for name, route in PAGES.items():
                    key = f"{name}-{width}-{scheme}"
                    messages = console.setdefault(key, [])
                    handler = lambda m, messages=messages: (
                        m.type in ("error", "warning")
                        and not any(s in m.text for s in IGNORED)
                        and messages.append(f"{m.type}: {m.text}")
                    )
                    page.on("console", handler)
                    page.on(
                        "pageerror",
                        lambda e, messages=messages: messages.append(f"pageerror: {e}"),
                    )
                    await page.goto(BASE + route)
                    await settle(page)
                    if width == 1440 or name in ("overview", "orders"):
                        await page.screenshot(path=OUT / f"{key}.png", full_page=True)
                    if width == 1440 and name == "orders":
                        await page.get_by_role("button", name="New order").click()
                        await page.wait_for_timeout(500)
                        await page.screenshot(
                            path=OUT / f"orders-new-order-dialog-{scheme}.png"
                        )
                        await page.get_by_role("button", name="Create order").click()
                        await page.wait_for_timeout(400)
                        await page.screenshot(
                            path=OUT / f"orders-new-order-validation-{scheme}.png"
                        )
                        await page.keyboard.press("Escape")
                        await page.wait_for_timeout(400)
                        await page.get_by_role("button", name="Account menu").click()
                        await page.wait_for_timeout(400)
                        await page.screenshot(path=OUT / f"user-menu-open-{scheme}.png")
                        await page.keyboard.press("Escape")
                        await page.get_by_role(
                            "button", name="Actions for order NW-4852"
                        ).click()
                        await page.wait_for_timeout(400)
                        await page.screenshot(
                            path=OUT / f"orders-row-menu-{scheme}.png"
                        )
                        await page.get_by_role("menuitem", name="Delete").click()
                        await page.wait_for_timeout(400)
                        await page.screenshot(
                            path=OUT / f"orders-delete-confirm-{scheme}.png"
                        )
                        await page.keyboard.press("Escape")
                    if width == 1440 and name == "settings":
                        for tab in ("Notifications", "Appearance"):
                            await page.get_by_role("tab", name=tab).click()
                            await page.wait_for_timeout(400)
                            await page.screenshot(
                                path=OUT / f"settings-{tab.lower()}-1440-{scheme}.png",
                                full_page=True,
                            )
                    if width == 375 and name == "overview":
                        await page.get_by_role("button", name="Open navigation").click()
                        await page.wait_for_timeout(600)
                        await page.screenshot(path=OUT / f"nav-drawer-375-{scheme}.png")
                        await page.keyboard.press("Escape")
                    page.remove_listener("console", handler)
                await context.close()
        await browser.close()
    (OUT / "console.json").write_text(json.dumps(console, indent=2))
    print(json.dumps({k: v for k, v in console.items() if v}, indent=2))


asyncio.run(main())
