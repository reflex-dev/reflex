"""Drive the main flows by role and name, and report console errors.

Run from dashboards/ui while the app runs: ``uv run python scripts/interact.py [base_url]``.
"""

import sys

from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"


def main() -> None:
    """Run the checks."""
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on(
            "console",
            lambda m: (
                errors.append(f"{m.type}: {m.text}")
                if m.type in ("error", "warning")
                else None
            ),
        )
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        page.goto(BASE + "/")
        page.wait_for_load_state("networkidle")
        page.get_by_role("radio", name="7 days").click(force=True)
        expect(page.get_by_text("vs. previous period")).to_be_visible()
        print("range 7d ok")

        page.goto(BASE + "/orders")
        page.wait_for_load_state("networkidle")
        expect(page.get_by_text("Showing 1–10 of 52 orders")).to_be_visible()
        page.get_by_role("button", name="Sort by total").click()
        expect(
            page.get_by_role("columnheader", name="Sort by total")
        ).to_have_attribute("aria-sort", "descending")
        print("sort ok")
        page.get_by_role("navigation", name="Orders pages").get_by_role(
            "button", name="2", exact=True
        ).click()
        expect(page.get_by_text("Showing 11–20 of 52 orders")).to_be_visible()
        print("pagination ok")
        page.get_by_role("searchbox", name="Search orders").last.fill("liam")
        page.wait_for_timeout(600)
        print(
            "search:",
            page
            .get_by_text("orders", exact=False)
            .filter(has_text="Showing")
            .first.inner_text(),
        )
        page.get_by_role("searchbox", name="Search orders").last.fill("")
        page.get_by_role("combobox", name="Filter by status").click()
        page.get_by_role("option", name="Refunded").click()
        page.wait_for_timeout(400)
        print("filter:", page.get_by_text("Showing").first.inner_text())
        page.get_by_role("combobox", name="Filter by status").click()
        page.get_by_role("option", name="All statuses").click()

        page.get_by_role("button", name="New order").click()
        page.get_by_role("button", name="Create order").click()
        expect(page.get_by_text("Enter the customer's name.")).to_be_visible()
        expect(page.get_by_text("Choose a channel.")).to_be_visible()
        print("validation ok")
        page.get_by_label("Customer name").fill("Grace Hopper")
        page.get_by_role("combobox", name="Channel").click()
        page.get_by_role("option", name="Retail").click()
        page.get_by_label("Amount").fill("249.5")
        page.get_by_role("button", name="Create order").click()
        expect(page.get_by_text("Order NW-2401 created")).to_be_visible()
        expect(page.get_by_role("dialog")).to_have_count(0)
        expect(page.get_by_role("rowheader", name="NW-2401")).to_be_visible()
        print("create ok")

        page.get_by_role("button", name="Actions for order NW-2401").click()
        page.get_by_role("menuitem", name="Refund").click()
        expect(page.get_by_text("Order NW-2401 refunded")).to_be_visible()
        print("refund ok")
        trigger = page.get_by_role("button", name="Actions for order NW-2401")
        trigger.focus()
        page.keyboard.press("Enter")
        page.keyboard.press("ArrowDown")
        page.get_by_role("menuitem", name="View").click()
        expect(page.get_by_role("dialog")).to_contain_text("Grace Hopper")
        page.keyboard.press("Escape")
        print("view ok")
        page.get_by_role("button", name="Actions for order NW-2401").click()
        page.get_by_role("menuitem", name="Delete").click()
        expect(page.get_by_role("alertdialog")).to_contain_text("Delete order NW-2401?")
        page.get_by_role("button", name="Delete order").click()
        expect(page.get_by_role("rowheader", name="NW-2401")).to_have_count(0)
        print("delete ok")

        page.get_by_role("searchbox", name="Search orders").first.fill("sofia")
        page.keyboard.press("Enter")
        page.wait_for_timeout(800)
        print("top search ->", page.url, page.get_by_text("Showing").first.inner_text())

        page.goto(BASE + "/customers")
        page.wait_for_load_state("networkidle")
        page.get_by_role("radio", name="Gold").click(force=True)
        page.wait_for_timeout(400)
        expect(page.get_by_text("5 customers")).to_be_visible()
        print("tier filter ok")

        page.goto(BASE + "/settings")
        page.wait_for_load_state("networkidle")
        page.get_by_label("Full name").fill("Jordan Q. Lee")
        expect(page.get_by_text("You have unsaved changes.")).to_be_visible()
        page.get_by_role("tab", name="Notifications").click()
        page.get_by_label("Weekly digest").click()
        page.get_by_label("SMS").click()
        page.get_by_label("Weekly", exact=True).click()
        slider = page.get_by_role("slider", name="Low-stock threshold")
        slider.focus()
        page.keyboard.press("ArrowRight")
        page.keyboard.press("ArrowRight")
        expect(page.get_by_text("35 units")).to_be_visible()
        page.get_by_role("tab", name="Appearance").click()
        page.get_by_text("Compact", exact=True).count()
        page.get_by_role("button", name="Save changes").click()
        expect(page.get_by_text("Settings saved")).to_be_visible()
        expect(page.get_by_text("All changes saved at", exact=False)).to_be_visible()
        print("settings ok")
        browser.close()
    print("console:", errors or "none")


if __name__ == "__main__":
    main()
