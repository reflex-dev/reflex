"""ModelWrapper add dialog: fill name/age, tick the owes_me checkbox, submit; then read the row back from sqlite.
Usage: driver/bin/python -I drive_add2.py <base_url> <label> <path to entgrid.db> [tick|untick]"""
import sqlite3, sys, time, uuid
from playwright.sync_api import sync_playwright

assert "/envs/driver/" in sys.executable, sys.executable
U, L, DB = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
TICK = sys.argv[4] == "tick" if len(sys.argv) > 4 else True
name = f"QA-{L}-{uuid.uuid4().hex[:6]}"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
    pg.goto(U + "/model")
    pg.wait_for_selector(".ag-header-cell-text", timeout=60000)
    time.sleep(2)
    pg.locator("button:has(svg.lucide-plus)").click()
    pg.wait_for_selector("input[name='name']", timeout=10000)
    pg.fill("input[name='name']", name)
    pg.fill("input[name='age']", "42")
    cb = pg.locator("[role='dialog'] button[role='checkbox']")
    if TICK: cb.click()
    print("checkbox aria-checked after click:", cb.get_attribute("aria-checked"))
    pg.locator("[role='dialog'] button:has-text('Add')").click()
    time.sleep(3)
    b.close()
row = sqlite3.connect(DB).execute("select name, age, owes_me from friend where name=?", (name,)).fetchone()
print("DB row:", row, "page_errors:", errs)
print("[PASS]" if row and row[2] == (1 if TICK else 0) else "[FAIL]", f"add dialog keeps ticked bool owes_me ({L}): row={row}")
