"""Drive the main flows in a browser and report what each one produced.

Run from dashboards/ui-design with the app running:
    uv run python scripts/check.py [base_url]
"""

import asyncio
import re
import sys

from playwright.async_api import async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"


async def main() -> None:
    """Run the checks and print the results."""
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
        page = await browser.new_page(viewport={"width": 1440, "height": 900})
        await page.goto(BASE + "/orders")
        await page.wait_for_load_state("networkidle")
        await page.wait_for_selector("main h1")
        await page.wait_for_timeout(800)
        first = lambda: page.locator("tbody tr").first.locator("th").inner_text()
        print("first row:", await first())
        await page.get_by_role("button", name="Total").click()
        await page.wait_for_timeout(300)
        print(
            "sorted by total desc, first total:",
            await page.locator("tbody tr").first.locator("td").nth(4).inner_text(),
        )
        await page.get_by_role("button", name="Total").click()
        await page.wait_for_timeout(300)
        print(
            "asc first total:",
            await page.locator("tbody tr").first.locator("td").nth(4).inner_text(),
        )
        print(
            "aria-sort:",
            await page.locator("th[aria-sort]:not([aria-sort=none])").inner_text(),
        )
        await (
            page
            .get_by_role("button", name="Go to page 3")
            .or_(page.get_by_role("button", name="3", exact=True))
            .first.click()
        )
        await page.wait_for_timeout(300)
        print(
            "page 3 range:",
            await page.get_by_text(re.compile(r"\d+–\d+ of \d+")).inner_text(),
        )
        await (
            page
            .get_by_role("combobox")
            .or_(page.locator("#status-filter"))
            .first.click()
        )
        await page.get_by_role("option", name="Refunded").click()
        await page.wait_for_timeout(300)
        print(
            "refunded filter rows:",
            await page.locator("tbody tr").count(),
            await page.get_by_text(re.compile(r"\d+–\d+ of \d+")).inner_text(),
        )
        await page.get_by_role("searchbox", name="Search orders").nth(1).fill("zzz")
        await page.wait_for_timeout(300)
        print("empty:", await page.get_by_text("No orders match").count())
        await page.get_by_role("searchbox", name="Search orders").nth(1).fill("")
        await page.locator("#status-filter").click()
        await page.get_by_role("option", name="All").click()
        await page.goto(BASE + "/orders")
        await page.wait_for_load_state("networkidle")
        await page.wait_for_selector("main h1")
        await page.wait_for_timeout(800)
        await page.get_by_role("button", name="New order").click()
        await page.get_by_label("Customer name").fill("Test Buyer")
        await page.locator("#new-channel").click()
        await page.get_by_role("option", name="Retail").click()
        await page.get_by_label("Amount (USD)").fill("249.5")
        await page.get_by_role("button", name="Create order").click()
        await page.wait_for_timeout(600)
        print("dialog open after create:", await page.get_by_role("dialog").count())
        print(
            "new first row:",
            await first(),
            await page.locator("tbody tr").first.locator("td").first.inner_text(),
        )
        print("toast:", await page.locator("[data-slot=toast]").all_inner_texts())
        await page.screenshot(path="screenshots/orders-created-toast-light.png")
        # Keyboard: open the first row's menu with Enter and move with arrows.
        await page.get_by_role("button", name="Actions for order").first.focus()
        await page.keyboard.press("Enter")
        await page.wait_for_timeout(300)
        await page.keyboard.press("ArrowDown")
        print("menu focus:", await page.evaluate("document.activeElement.textContent"))
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(200)
        print(
            "focus returned:",
            await page.evaluate("document.activeElement.getAttribute('aria-label')"),
        )
        await page.screenshot(
            path="screenshots/focus-ring-light.png",
            clip={"x": 1100, "y": 220, "width": 340, "height": 120},
        )
        await page.goto(BASE + "/settings")
        await page.wait_for_load_state("networkidle")
        await page.wait_for_selector("main h1")
        await page.wait_for_timeout(800)
        await page.get_by_label("Full name").fill("Morgan R.")
        await page.get_by_role("button", name="Save changes").click()
        await page.wait_for_timeout(500)
        print(
            "settings status:",
            await page.get_by_text("Saved at").count(),
            await page.locator("[data-slot=toast]").all_inner_texts(),
        )
        await page.goto(BASE + "/customers")
        await page.wait_for_load_state("networkidle")
        await page.wait_for_selector("main h1")
        await page.wait_for_timeout(800)
        await page.locator("label[data-rx-segmented-item]", has_text="Gold").click()
        await page.wait_for_timeout(300)
        print(
            "gold:", await page.get_by_text(re.compile(r"^\d+ customers$")).inner_text()
        )
        await page.get_by_role("searchbox", name="Search customers").fill("an")
        await page.wait_for_timeout(300)
        print(
            "gold + 'an':",
            await page.get_by_text(re.compile(r"^\d+ customers$")).inner_text(),
        )
        await page.goto(BASE + "/")
        await page.wait_for_load_state("networkidle")
        await page.wait_for_selector("main h1")
        await page.wait_for_timeout(800)
        total = page.get_by_text(re.compile(r"^\$[\d,]+$")).first
        before = await total.inner_text()
        await page.locator("label[data-rx-segmented-item]", has_text="7 days").click()
        await page.wait_for_timeout(400)
        print("revenue 30d -> 7d:", before, "->", await total.inner_text())
        await browser.close()


asyncio.run(main())
