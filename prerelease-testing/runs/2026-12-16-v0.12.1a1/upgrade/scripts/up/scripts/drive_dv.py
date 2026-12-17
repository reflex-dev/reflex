"""Drive the reflex-examples `data_visualisation` app (SQLModel table + radix dialogs with forms).

Usage: drive_dv.py <url> <outdir> <tag> [mode]
  mode full (default): on_load seeds the Covid table from xlsx (or not: pandas/openpyxl), counts rows,
       Add dialog -> fill -> form "Submit" (type=submit, NOT inside dialog.close) -> "Submit Item"
       (dialog.close button OUTSIDE the form, on_click=add_item) -> window_alert -> +1 row;
       Add dialog -> Enter inside an input submits the form (reset_on_submit) -> Cancel (dialog.close) = no row;
       Edit dialog (trigger on_click lambda get_item) -> change zone -> Submit -> Submit Item -> row updated;
       Delete last row -> -1; sort select; reload -> persisted.
  mode persist: only count rows / find the QA rows written by a previous run (in-place upgrade check).
Every dialog interaction is relevant to radix #8233 (dialog.close submit-before-close wrapper).
"""
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import CHROMIUM, Run, guard_driver_python, wait_for  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402

guard_driver_python()
URL, OUT, TAG = sys.argv[1:4]
MODE = sys.argv[4] if len(sys.argv) > 4 else "full"
run = Run(TAG, OUT)
FIELDS = ["state", "zone", "total_cases", "active", "discharged", "deaths", "active_ratio",
          "discharge_ratio", "discharge_avg", "death_ratio", "death_avg", "population"]
alerts: list[str] = []


def total(page):
    m = re.search(r"Total: (\d+) Items", page.inner_text("body"))
    return int(m.group(1)) if m else None


def rows(page):
    return page.locator("tbody tr").count()


def cell_texts(page, state_name):
    r = page.locator("tbody tr").filter(has_text=state_name)
    return [c.strip() for c in r.first.locator("td").all_inner_texts()] if r.count() else None


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROMIUM)
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
    page = ctx.new_page()
    run.attach(page, "main")

    def on_dialog(d):
        alerts.append(d.message)
        d.accept()

    page.on("dialog", on_dialog)
    page.goto(URL, wait_until="load")
    ok = wait_for(lambda: total(page) is not None and rows(page) == total(page), 40)
    n0 = total(page)
    run.notes["initial_total"] = n0
    run.check("load: on_load populates table, Total == rows", bool(ok) and n0 is not None, f"total={n0} rows={rows(page)}")
    run.check("load: seed data from covid_data.xlsx present (>0 rows)", "pass" if (n0 or 0) > 0 else "anomaly", n0)
    run.shot(page, "01_loaded")

    if MODE == "persist":
        qa = cell_texts(page, "QA-Upgrade-State")
        run.check("persist: QA row written by the base run is still listed", qa is not None, qa)
        run.notes["qa_row"] = qa
        browser.close()
        sys.exit(run.finish())

    # --- Add via form submit + Submit Item (dialog.close outside the form)
    page.get_by_role("button", name="Add New Item").click()
    dlg = page.get_by_role("dialog")
    dlg.wait_for(timeout=10000)
    for f in FIELDS:
        dlg.locator(f'input[name="{f}"]').fill("QA-Upgrade-State" if f == "state" else f"{f}-1")
    run.shot(page, "02_add_filled")
    dlg.get_by_role("button", name="Submit", exact=True).click()
    time.sleep(0.8)
    vals = [dlg.locator(f'input[name="{f}"]').input_value() for f in FIELDS[:2]]
    run.check("add: form Submit (type=submit) resets inputs (reset_on_submit) and keeps dialog open",
              dlg.is_visible() and vals == ["", ""], f"visible={dlg.is_visible()} vals={vals}")
    na = len(alerts)
    dlg.get_by_role("button", name="Submit Item").click()
    ok = wait_for(lambda: total(page) == (n0 or 0) + 1, 10)
    time.sleep(0.5)
    run.check("add: Submit Item (dialog.close, on_click=add_item) closes dialog + adds row + window_alert",
              bool(ok) and not page.get_by_role("dialog").is_visible() and alerts[na:] == ["Item has been added."],
              f"total={total(page)} dialog_visible={page.get_by_role('dialog').is_visible()} alerts={alerts[na:]}")
    run.check("add: new row content", cell_texts(page, "QA-Upgrade-State") is not None and "zone-1" in (cell_texts(page, "QA-Upgrade-State") or []),
              cell_texts(page, "QA-Upgrade-State"))
    run.shot(page, "03_added")

    # --- Enter inside an input submits the form; Cancel closes without adding
    n1 = total(page)
    page.get_by_role("button", name="Add New Item").click()
    dlg = page.get_by_role("dialog")
    dlg.wait_for(timeout=10000)
    dlg.locator('input[name="state"]').fill("QA-Enter")
    dlg.locator('input[name="state"]').press("Enter")
    time.sleep(0.8)
    run.check("add-enter: Enter in input submits form (inputs reset), dialog stays open",
              dlg.is_visible() and dlg.locator('input[name="state"]').input_value() == "",
              dlg.locator('input[name="state"]').input_value() if dlg.is_visible() else "closed")
    na = len(alerts)
    dlg.get_by_role("button", name="Cancel").click()
    time.sleep(1.0)
    run.check("add-cancel: Cancel (untyped button in dialog.close, outside form) closes, no row, no alert",
              not page.get_by_role("dialog").is_visible() and total(page) == n1 and alerts[na:] == [],
              f"dialog_visible={page.get_by_role('dialog').is_visible()} total={total(page)} alerts={alerts[na:]}")

    # --- Edit the QA row
    row = page.locator("tbody tr").filter(has_text="QA-Upgrade-State").first
    row.locator("button").first.click()
    dlg = page.get_by_role("dialog")
    dlg.wait_for(timeout=10000)
    time.sleep(0.5)
    dv = dlg.locator('input[name="zone"]').input_value()
    run.check("edit: dialog inputs prefilled from current_item (get_item via trigger on_click lambda)", dv == "zone-1", dv)
    dlg.locator('input[name="zone"]').fill("zone-EDITED")
    dlg.get_by_role("button", name="Submit", exact=True).click()
    time.sleep(0.8)
    dlg.get_by_role("button", name="Submit Item").click()
    ok = wait_for(lambda: "zone-EDITED" in (cell_texts(page, "QA-Upgrade-State") or []), 10)
    run.check("edit: Submit + Submit Item updates the row in DB/table", bool(ok), cell_texts(page, "QA-Upgrade-State"))
    run.shot(page, "04_edited")

    # --- add a throwaway row then delete it
    page.get_by_role("button", name="Add New Item").click()
    dlg = page.get_by_role("dialog")
    dlg.wait_for(timeout=10000)
    for f in FIELDS:
        dlg.locator(f'input[name="{f}"]').fill("QA-Delete-Me" if f == "state" else "x")
    dlg.get_by_role("button", name="Submit", exact=True).click()
    time.sleep(0.6)
    dlg.get_by_role("button", name="Submit Item").click()
    wait_for(lambda: cell_texts(page, "QA-Delete-Me") is not None, 10)
    n2 = total(page)
    page.locator("tbody tr").filter(has_text="QA-Delete-Me").first.get_by_role("button", name="Delete").click()
    ok = wait_for(lambda: total(page) == n2 - 1 and cell_texts(page, "QA-Delete-Me") is None, 10)
    run.check("delete: Delete button (on_click lambda with arg) removes row", bool(ok), f"{n2} -> {total(page)}")

    # --- sort
    page.get_by_role("combobox").click()
    page.get_by_role("option", name="state", exact=True).click()
    time.sleep(1.5)
    states = [r.locator("td").nth(1).inner_text() for r in page.locator("tbody tr").all()[:200]]
    run.check("sort: select 'state' sorts rows by state", states == sorted(states) and len(states) > 1, states[:5])

    # --- reload persists
    page.reload(wait_until="load")
    ok = wait_for(lambda: "zone-EDITED" in (cell_texts(page, "QA-Upgrade-State") or []), 30)
    run.check("reload: edited QA row persisted in sqlite", bool(ok), cell_texts(page, "QA-Upgrade-State"))
    run.notes["alerts"] = alerts
    run.shot(page, "05_reload")
    browser.close()
sys.exit(run.finish())
