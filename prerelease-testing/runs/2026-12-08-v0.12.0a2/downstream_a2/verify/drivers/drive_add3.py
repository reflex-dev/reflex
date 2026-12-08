"""Verifier variant of drive_add2: add a row through the ModelWrapper add dialog on <route>, tick the checkboxes of the
named bool fields (comma list, may be empty), then read the row from sqlite. Fields not ticked must store False.
Usage: driver/bin/python -I drive_add3.py <base_url> <route> <db> <table> <text_field> <extra_json> <tick_fields> <bool_fields>"""
import json, sqlite3, sys, time, uuid
from playwright.sync_api import sync_playwright

assert "/envs/driver/" in sys.executable, sys.executable
U, ROUTE, DB, TABLE, TF = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
EXTRA = json.loads(sys.argv[6]); TICK = [f for f in sys.argv[7].split(",") if f]; BOOLS = [f for f in sys.argv[8].split(",") if f]
val = f"QA-{uuid.uuid4().hex[:6]}"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page(); errs = []; cons = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
    pg.on("console", lambda m: cons.append(f"{m.type}: {m.text[:200]}") if m.type in ("error", "warning") else None)
    pg.goto(U + ROUTE)
    pg.wait_for_selector(".ag-header-cell-text", timeout=60000); time.sleep(2)
    pg.locator("button:has(svg.lucide-plus)").click()
    pg.wait_for_selector(f"input[name='{TF}']", timeout=10000)
    pg.fill(f"input[name='{TF}']", val)
    for k, v in EXTRA.items():
        pg.fill(f"input[name='{k}']", str(v))
    for f in TICK:
        cb = pg.locator("[role='dialog'] tr").filter(has=pg.get_by_text(f, exact=True)).locator("button[role='checkbox']")
        cb.click(); print(f"ticked {f}: aria-checked={cb.get_attribute('aria-checked')}")
    pg.locator("[role='dialog'] button:has-text('Add')").click(); time.sleep(3)
    b.close()
cols = ", ".join([TF] + BOOLS)
row = sqlite3.connect(DB).execute(f"select {cols} from {TABLE} where {TF}=?", (val,)).fetchone()
want = tuple([val] + [1 if f in TICK else 0 for f in BOOLS])
print("DB row:", row, "want:", want, "page_errors:", errs, "console:", cons[:5])
print("[PASS]" if row == want else "[FAIL]", f"{ROUTE} add ticks={TICK} row={row}")
