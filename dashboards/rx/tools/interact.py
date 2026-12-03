"""Drive every interactive feature and report failures and console output.

Usage: uv run python tools/interact.py [base_url]
"""

import sys

from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"


def main() -> None:
    """Run the interaction checks."""
    messages: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on(
            "console",
            lambda m: (
                m.type in {"error", "warning"}
                and messages.append(f"{m.type}: {m.text}")
            ),
        )
        page.on("pageerror", lambda e: messages.append(f"pageerror: {e}"))

        page.goto(BASE + "/")
        expect(page.get_by_text("in the last 30 days")).to_be_visible(timeout=30000)
        page.get_by_role("radio", name="7 days").click()
        expect(page.get_by_text("in the last 7 days")).to_be_visible()
        print("overview range ok")

        page.get_by_role("searchbox", name="Search orders").fill("Isla")
        page.keyboard.press("Enter")
        page.wait_for_url("**/orders")
        expect(page.get_by_role("textbox", name="Search orders")).to_have_value("Isla")
        rows = page.locator("tbody tr")
        expect(rows.first).to_contain_text("Isla")
        print("global search ok:", rows.count(), "rows")
        page.get_by_role("button", name="Clear search").click()
        expect(page.get_by_text("Showing 1–10 of 50")).to_be_visible()

        total = page.locator("tbody tr").first.locator("td").nth(4)
        page.get_by_role("button", name="Sort by total").click()
        expect(page.locator("th[aria-sort=descending]")).to_contain_text("Total")
        expect(total).not_to_have_text("$304.04")
        first_desc = total.inner_text()
        page.get_by_role("button", name="Sort by total").click()
        expect(page.locator("th[aria-sort=ascending]")).to_contain_text("Total")
        expect(total).not_to_have_text(first_desc)
        print("sort total desc/asc:", first_desc, total.inner_text())

        page.get_by_role("button", name="Page 3").click()
        expect(page.get_by_text("Showing 21–30 of 50")).to_be_visible()
        page.get_by_role("button", name="Next page").click()
        expect(page.get_by_text("Showing 31–40 of 50")).to_be_visible()
        print("pagination ok")

        page.get_by_role("combobox", name="Filter by status").click()
        page.get_by_role("option", name="Refunded").click()
        expect(page.get_by_text("Showing 1–", exact=False)).to_be_visible()
        statuses = {
            t.strip() for t in rows.locator("td:nth-child(5)").all_inner_texts()
        }
        print("status filter:", statuses)
        assert statuses == {"Refunded"}
        page.get_by_role("combobox", name="Filter by status").click()
        page.get_by_role("option", name="All statuses").click()

        page.get_by_role("button", name="New order").click()
        page.get_by_role("button", name="Create order").click()
        expect(page.get_by_text("Enter the customer's name.")).to_be_visible()
        expect(page.get_by_text("Enter an amount greater than 0.")).to_be_visible()
        print("validation ok")
        page.get_by_label("Customer name").fill("Test Buyer")
        page.get_by_label("Amount (USD)").fill("199.5")
        page.get_by_role("button", name="Create order").click()
        expect(page.get_by_role("dialog")).to_have_count(0)
        expect(page.get_by_text("Order NW-1251 created")).to_be_visible()
        expect(rows.first).to_contain_text("Test Buyer")
        expect(page.get_by_text("Showing 1–10 of 51")).to_be_visible()
        print("create ok")

        page.get_by_role("button", name="Actions for order NW-1251").click()
        page.get_by_role("menuitem", name="View").click()
        expect(page.get_by_role("dialog")).to_contain_text("$199.50")
        page.keyboard.press("Escape")
        page.get_by_role("button", name="Actions for order NW-1251").click()
        page.get_by_role("menuitem", name="Refund").click()
        expect(rows.first).to_contain_text("Refunded")
        print("view/refund ok")

        page.get_by_role("button", name="Actions for order NW-1251").click()
        page.get_by_role("menuitem", name="Delete").click()
        expect(page.get_by_role("alertdialog")).to_contain_text("Delete order NW-1251?")
        page.get_by_role("button", name="Cancel").click()
        expect(page.get_by_text("Showing 1–10 of 51")).to_be_visible()
        page.get_by_role("button", name="Actions for order NW-1251").click()
        # Keyboard: open the menu item with Enter.
        page.get_by_role("menuitem", name="Delete").focus()
        page.keyboard.press("Enter")
        page.get_by_role("button", name="Delete order").click()
        expect(page.get_by_text("Showing 1–10 of 50")).to_be_visible()
        print("delete ok")

        page.get_by_role("link", name="Customers").click()
        page.wait_for_url("**/customers")
        page.get_by_role("radio", name="Platinum").click()
        expect(page.get_by_text("1 customer", exact=True)).to_be_visible()
        page.get_by_role("radio", name="All").click()
        page.get_by_role("textbox", name="Search customers").fill("ava")
        expect(page.get_by_text("1 customer", exact=True)).to_be_visible()
        print("customers ok")

        page.get_by_role("link", name="Settings").click()
        page.wait_for_url("**/settings")
        page.get_by_label("Company").fill("Northwind Ltd")
        expect(page.get_by_text("You have unsaved changes.")).to_be_visible()
        page.get_by_role("tab", name="Notifications").click()
        page.get_by_role("switch", name="Push notifications").click()
        page.get_by_role("checkbox", name="New customers").click()
        page.get_by_role("tab", name="Appearance").click()
        page.get_by_role("radio", name="Compact").click()
        slider = page.get_by_role("slider")
        slider.focus()
        page.keyboard.press("ArrowRight")
        expect(page.get_by_text("30 units")).to_be_visible()
        page.get_by_role("button", name="Save changes").click()
        expect(page.get_by_text("Settings saved")).to_be_visible()
        expect(page.get_by_text("Saved at", exact=False)).to_be_visible()
        print("settings ok")

        page.get_by_role("button", name="Toggle dark mode").click()
        expect(page.locator("html")).to_have_class("dark", timeout=3000)
        page.get_by_role("button", name="Open user menu").click()
        page.keyboard.press("ArrowDown")
        expect(page.get_by_role("menuitem", name="Profile")).to_be_visible()
        page.keyboard.press("Escape")
        print("theme + menu ok")

        page.set_viewport_size({"width": 375, "height": 812})
        page.get_by_role("button", name="Open navigation").click()
        page.get_by_role("dialog").get_by_role("link", name="Orders").click()
        page.wait_for_url("**/orders")
        expect(page.get_by_role("dialog")).to_have_count(0)
        print("mobile drawer ok")
        browser.close()
    print("console:", messages or "none")


if __name__ == "__main__":
    main()
