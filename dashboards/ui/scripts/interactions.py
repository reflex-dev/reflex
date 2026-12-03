"""Drive every feature of the dashboard in the browser and check what it shows."""

import sys

from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"


def main():
    """Run the checks, printing each and any console error or warning."""
    log = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on(
            "console", lambda m: m.type in ("error", "warning") and log.append(m.text)
        )
        page.on("pageerror", lambda e: log.append(str(e)))

        page.goto(BASE + "/", wait_until="networkidle")
        page.get_by_text("Total $167,861").wait_for()
        page.locator("label", has_text="7 days").click()
        expect(page.get_by_text("Total $", exact=False).first).not_to_have_text(
            "Total $167,861"
        )
        print(
            "range switch ok:",
            page.get_by_text("Total $", exact=False).first.inner_text(),
        )

        # The user menu, by keyboard.
        page.get_by_role("button", name="Account menu").focus()
        page.keyboard.press("Enter")
        expect(page.get_by_role("menuitem", name="Profile")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.get_by_role("menuitem", name="Profile")).to_be_hidden()
        print("user menu keyboard ok")

        # The global search goes to the orders page.
        page.get_by_role("searchbox", name="Search orders").first.fill("Liam")
        page.keyboard.press("Enter")
        page.wait_for_url("**/orders")
        expect(
            page.get_by_role("searchbox", name="Search orders").nth(1)
        ).to_have_value("Liam")
        print(
            "global search ok:",
            page.get_by_text(" of ", exact=False).first.inner_text(),
        )

        page.get_by_role("searchbox", name="Search orders").nth(1).fill("")
        page.wait_for_timeout(500)
        page.get_by_role("combobox", name="Filter by status").click()
        page.get_by_role("option", name="Pending").click()
        page.wait_for_timeout(300)
        statuses = page.locator("tbody tr td:nth-child(5)").all_inner_texts()
        assert statuses and set(statuses) == {"Pending"}, statuses
        print("status filter ok:", len(statuses))
        page.get_by_role("combobox", name="Filter by status").click()
        page.get_by_role("option", name="All statuses").click()

        page.get_by_role("button", name="Total").click()
        page.wait_for_timeout(300)
        totals = page.locator("tbody tr td:nth-child(6)").all_inner_texts()
        nums = [float(t.strip("$").replace(",", "")) for t in totals]
        assert nums == sorted(nums, reverse=True), nums
        page.get_by_role("button", name="Total").click()
        page.wait_for_timeout(300)
        nums = [
            float(t.strip("$").replace(",", ""))
            for t in page.locator("tbody tr td:nth-child(6)").all_inner_texts()
        ]
        assert nums == sorted(nums), nums
        print("sort ok")

        page.get_by_role("button", name="Next").click()
        expect(page.get_by_text("11–20 of 50")).to_be_visible()
        page.get_by_role("button", name="Last page").click()
        expect(page.get_by_text("41–50 of 50")).to_be_visible()
        page.get_by_role("button", name="First page").click()
        print("pagination ok")

        page.get_by_role("button", name="New order").click()
        page.get_by_role("button", name="Create order").click()
        expect(page.get_by_text("Enter the customer's name.")).to_be_visible()
        page.get_by_label("Customer name").fill("Test Buyer")
        page.get_by_role("combobox", name="Channel").click()
        page.get_by_role("option", name="Retail").click()
        page.get_by_label("Amount (USD)").fill("123.45")
        page.keyboard.press("Enter")
        expect(
            page.get_by_text("Order NW-1051 for Test Buyer was created.")
        ).to_be_visible()
        expect(page.get_by_role("dialog")).to_be_hidden()
        expect(page.get_by_text("1–10 of 51")).to_be_visible()
        print("new order ok")

        page.get_by_role("button", name="Actions for order NW-1051").click()
        page.get_by_role("menuitem", name="View").click()
        expect(page.get_by_role("dialog", name="Order NW-1051")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_be_hidden()
        page.get_by_role("button", name="Actions for order NW-1051").click()
        page.get_by_role("menuitem", name="Refund").click()
        expect(page.get_by_text("Order NW-1051 was refunded.")).to_be_visible()
        page.get_by_role("button", name="Actions for order NW-1051").click()
        page.get_by_role("menuitem", name="Delete").click()
        expect(page.get_by_role("alertdialog")).to_be_visible()
        page.get_by_role("button", name="Delete order").click()
        expect(page.get_by_text("Order NW-1051 was deleted.")).to_be_visible()
        expect(page.get_by_text("1–10 of 50")).to_be_visible()
        print("view/refund/delete ok")

        page.goto(BASE + "/customers", wait_until="networkidle")
        page.locator("label", has_text="Bronze").click()
        expect(page.get_by_text("4 customers")).to_be_visible()
        page.get_by_role("searchbox", name="Search customers").fill("zara")
        expect(page.get_by_text("1 customers")).to_be_visible()
        print("customers filter ok")

        page.goto(BASE + "/settings", wait_until="networkidle")
        page.get_by_label("Full name").fill("Jordan A.")
        page.get_by_role("tab", name="Notifications").click()
        page.get_by_label("Push notifications").click()
        expect(page.get_by_label("Push notifications")).to_be_checked()
        page.get_by_label("Low stock").first.click()
        expect(page.get_by_label("Low stock").first).to_be_checked()
        expect(page.get_by_text("You have unsaved changes.")).to_be_visible()
        slider = page.get_by_role("slider", name="Low-stock threshold")
        slider.focus()
        page.keyboard.press("ArrowRight")
        expect(page.get_by_text("25 units")).to_be_visible()
        page.get_by_role("button", name="Save changes").click()
        expect(page.get_by_text("Settings saved.")).to_be_visible()
        expect(page.get_by_text("All changes saved at", exact=False)).to_be_visible()
        print("settings save ok")
        page.get_by_role("tab", name="Profile").click()
        page.get_by_label("Full name").fill("Someone else")
        page.get_by_role("button", name="Cancel").click()
        expect(page.get_by_label("Full name")).to_have_value("Jordan A.")
        print("settings cancel ok")

        # Narrow screens: the drawer opens from the menu button and closes on Escape.
        page.set_viewport_size({"width": 375, "height": 812})
        page.get_by_role("button", name="Open navigation").click()
        expect(page.get_by_role("link", name="Orders")).to_be_visible()
        page.get_by_role("link", name="Orders").click()
        page.wait_for_url("**/orders")
        expect(page.get_by_role("button", name="Close navigation")).to_be_hidden()
        print("mobile drawer ok")
        browser.close()
    print("console:", log)


if __name__ == "__main__":
    main()
