"""Drive the dashboard's interactions in Chromium and report what happened.

Usage: uv run python scripts/interact.py [base_url]
"""

import sys

from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"


def first_cell(page):
    """The order id in the first row of the orders table.

    Args:
        page: The page.

    Returns:
        The text.
    """
    return page.locator("tbody tr").first.locator("th").inner_text()


def main():
    """Run the checks, printing one line per check."""
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on(
            "console",
            lambda m: errors.append(m.text) if m.type in ("error", "warning") else None,
        )
        page.on("pageerror", lambda e: errors.append(str(e)))

        page.goto(BASE + "/")
        page.wait_for_load_state("networkidle")
        expect(page.get_by_role("link", name="Overview")).to_have_attribute(
            "aria-current", "page"
        )
        page.locator("label").filter(has_text="7 days").first.click()
        expect(page.get_by_text("vs previous 7 days")).to_be_visible()
        page.locator("label").filter(has_text="90 days").first.click()
        expect(page.get_by_text("vs previous 90 days")).to_be_visible()
        print("overview: range switch ok")

        # Keyboard: Tab into the user menu and open it with Enter.
        trigger = page.get_by_role("button", name="Account menu for Jordan Rivera")
        trigger.focus()
        page.keyboard.press("Enter")
        expect(page.get_by_role("menuitem", name="Profile")).to_be_visible()
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Escape")
        expect(page.get_by_role("menuitem", name="Profile")).to_be_hidden()
        print("user menu: keyboard ok")

        # Global search
        search = page.get_by_role("searchbox", name="Search orders").first
        search.fill("Kenji")
        search.press("Enter")
        page.wait_for_url("**/orders")
        page.wait_for_timeout(500)
        rows = page.locator("tbody tr")
        names = rows.locator("td").nth(0).all_inner_texts()
        print("global search ->", page.url, rows.count(), "rows; first customer", names)

        page.goto(BASE + "/orders")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(400)
        box = page.get_by_role("searchbox", name="Search orders").nth(1)
        box.fill("")
        page.wait_for_timeout(500)
        expect(page.get_by_text("Showing 1–10 of 52 orders")).to_be_visible()
        print("orders: first row", first_cell(page))

        page.get_by_role("button", name="Sort by Total").click()
        page.wait_for_timeout(300)
        top = page.locator("tbody tr").first.locator("td").nth(4).inner_text()
        page.get_by_role("button", name="Sort by Total").click()
        page.wait_for_timeout(300)
        bottom = page.locator("tbody tr").first.locator("td").nth(4).inner_text()
        print("sort by total desc/asc:", top, bottom)
        sort_attr = page.locator("th[aria-sort='ascending']").inner_text()
        print("aria-sort ascending on:", sort_attr)

        page.get_by_role("button", name="Next page").click()
        expect(page.get_by_text("Showing 11–20 of 52 orders")).to_be_visible()
        page.get_by_role("button", name="Last page").click()
        expect(page.get_by_text("Showing 51–52 of 52 orders")).to_be_visible()
        print("pagination ok")

        page.get_by_role("combobox", name="Status").click()
        page.get_by_role("option", name="Pending").click()
        page.wait_for_timeout(400)
        statuses = set(page.locator("tbody tr td:nth-child(5)").all_inner_texts())
        print(
            "status filter Pending ->",
            statuses,
            page.get_by_text("Showing").first.inner_text(),
        )
        page.get_by_role("combobox", name="Status").click()
        page.get_by_role("option", name="All").click()

        box.fill("zzzz")
        expect(page.get_by_text("No orders match your filters.")).to_be_visible()
        box.fill("")
        page.wait_for_timeout(400)
        print("empty state ok")

        # New order: validation then success
        page.get_by_role("button", name="New order").click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_be_visible()
        dialog.get_by_role("button", name="Create order").click()
        expect(dialog.get_by_text("Enter the customer's name.")).to_be_visible()
        expect(
            dialog.get_by_text("Enter an amount, for example 129.90.")
        ).to_be_visible()
        print("validation ok")
        dialog.get_by_label("Customer name").fill("Test Buyer")
        dialog.get_by_label("Amount (USD)").fill("199.5")
        dialog.get_by_role("combobox").click()
        page.get_by_role("option", name="Retail").click()
        dialog.get_by_role("switch").click()
        dialog.get_by_role("button", name="Create order").click()
        expect(page.get_by_role("dialog")).to_be_hidden()
        expect(
            page.get_by_text("Order NW-1053 for Test Buyer ($199.50) was created.")
        ).to_be_visible()
        row = page.locator("tbody tr").first
        print("created row:", row.inner_text().replace("\n", " | "))

        # Row actions: view, refund, delete
        page.get_by_role("button", name="Actions for order NW-1053").click()
        page.get_by_role("menuitem", name="View").click()
        expect(page.get_by_role("dialog")).to_contain_text("Test Buyer")
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_be_hidden()
        page.get_by_role("button", name="Actions for order NW-1053").click()
        page.get_by_role("menuitem", name="Refund").click()
        expect(page.locator("tbody tr").first).to_contain_text("Refunded")
        page.get_by_role("button", name="Actions for order NW-1053").click()
        page.get_by_role("menuitem", name="Delete").click()
        alert = page.get_by_role("alertdialog")
        expect(alert).to_contain_text("Delete order NW-1053?")
        alert.get_by_role("button", name="Cancel").click()
        expect(alert).to_be_hidden()
        page.get_by_role("button", name="Actions for order NW-1053").click()
        page.get_by_role("menuitem", name="Delete").click()
        page.get_by_role("alertdialog").get_by_role(
            "button", name="Delete order"
        ).click()
        expect(page.get_by_text("Order NW-1053 was deleted.")).to_be_visible()
        print("row actions ok; first row now", first_cell(page))

        page.wait_for_timeout(1500)
        print(
            "before nav",
            page.evaluate(
                "() => ({dlg: [...document.querySelectorAll('[role=dialog],[role=alertdialog],[role=menu],[role=listbox]')].map(e => e.getAttribute('role') + e.getAttribute('data-slot')), inertEls: [...document.querySelectorAll('[inert]')].map(e => e.tagName + e.className.slice(0,20)), inert: [...document.querySelectorAll('[inert],[aria-hidden=true][data-aria-hidden]')].length, html: document.documentElement.getAttribute('style'), body: document.body.getAttribute('style'), pe: getComputedStyle(document.body).pointerEvents})"
            ),
        )
        # Customers
        page.get_by_role("link", name="Customers").click()
        expect(page).to_have_url(BASE + "/customers")
        page.locator("label").filter(has_text="Gold").first.click()
        page.wait_for_timeout(400)
        print(
            "customers gold:",
            page.get_by_text("customers", exact=False).first.inner_text(),
        )
        page.get_by_role("searchbox", name="Search customers").fill("kenji")
        page.wait_for_timeout(500)
        print("customers gold+kenji:", page.locator("h2").all_inner_texts())

        # Settings
        page.get_by_role("link", name="Settings").first.click()
        expect(page).to_have_url(BASE + "/settings")
        page.get_by_label("Full name").fill("Jordan R.")
        expect(page.get_by_text("You have unsaved changes.")).to_be_visible()
        page.get_by_role("tab", name="Notifications").click()
        page.get_by_role("switch").nth(1).click()
        page.get_by_label("Low stock").click()
        page.get_by_label("Friday").click()
        slider = page.get_by_role("slider")
        slider.focus()
        page.keyboard.press("ArrowRight")
        page.keyboard.press("ArrowRight")
        expect(page.get_by_text("35 units")).to_be_visible()
        page.get_by_role("tab", name="Appearance").click()
        page.locator("label").filter(has_text="Compact").first.click()
        page.get_by_role("button", name="Save changes").click()
        expect(page.get_by_text("Settings saved at")).to_be_visible()
        expect(page.get_by_text("All changes saved.")).to_be_visible()
        print("settings save ok")
        page.get_by_role("tab", name="Profile").click()
        page.get_by_label("Role").fill("Something else")
        page.get_by_role("button", name="Cancel").click()
        expect(page.get_by_label("Role")).to_have_value("Operations lead")
        print("settings cancel ok")
        browser.close()
    print("console:", errors)


if __name__ == "__main__":
    main()
