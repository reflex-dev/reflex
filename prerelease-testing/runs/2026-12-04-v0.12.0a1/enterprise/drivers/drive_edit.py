"""ModelWrapper inline cell edit (value_setter -> queueEvents(...) in the column def, #7870 scope) + row selection.
Usage: driver/bin/python -I drive_edit.py <base_url> <label> <path to entgrid.db>"""
import sqlite3, sys, time
from playwright.sync_api import sync_playwright

assert "/envs/driver/" in sys.executable, sys.executable
U, L, DB = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
errs, cons = [], []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e)[:300]))
    pg.on("console", lambda m: cons.append(f"{m.type}: {m.text[:200]}") if m.type in ("error", "warning") and "AG Grid" not in m.text and "*" not in m.text else None)
    pg.goto(U + "/model")
    pg.wait_for_selector(".ag-row .ag-cell[col-id='name']:has-text('Friend 00')", timeout=60000)
    cell = pg.locator(".ag-row[row-index='0'] .ag-cell[col-id='age']")
    cell.dblclick()
    time.sleep(0.5)
    pg.keyboard.press("Control+A"); pg.keyboard.type("77"); pg.keyboard.press("Enter")
    time.sleep(3)
    shown = cell.inner_text()
    b.close()
row = sqlite3.connect(DB).execute("select name, age from friend where name='Friend 00'").fetchone()
print("cell shows:", shown, "DB:", row, "page_errors:", errs, "console:", cons[:6])
print("[PASS]" if row and row[1] == 77 else "[FAIL]", f"inline edit persisted via value_setter ({L})")
