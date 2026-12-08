"""Verifier probe for E-2: submit the ModelWrapper add dialog with owes_me ticked and print the on_add websocket payload.
Usage: driver/bin/python -I probe_add_payload.py <frontend_url> <label> <out_json>"""
import json, sys, time, uuid
from playwright.sync_api import sync_playwright

assert "/envs/driver/" in sys.executable, sys.executable
U, L, OUT = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
name = f"QAV-{L}-{uuid.uuid4().hex[:6]}"
frames = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("websocket", lambda ws: ws.on("framesent", lambda f: frames.append(f) if "on_add" in str(f) else None))
    pg.goto(U + "/model")
    pg.wait_for_selector(".ag-header-cell-text", timeout=60000)
    time.sleep(2)
    pg.locator("button:has(svg.lucide-plus)").click()
    pg.wait_for_selector("input[name='name']", timeout=10000)
    pg.fill("input[name='name']", name)
    pg.fill("input[name='age']", "42")
    cb = pg.locator("[role='dialog'] button[role='checkbox']")
    cb.click()
    dom = pg.evaluate("""() => { const c = document.querySelector("[role='dialog'] button[role='checkbox']");
        return {id: c.id, name: c.getAttribute('name'), aria: c.getAttribute('aria-checked'),
                hidden_inputs: [...document.querySelectorAll("[role='dialog'] input")].map(i => ({name: i.name, type: i.type, checked: i.checked, value: i.value}))}; }""")
    pg.locator("[role='dialog'] button:has-text('Add')").click()
    time.sleep(3)
    b.close()
res = {"label": L, "checkbox_dom": dom, "on_add_frames": [str(f)[:600] for f in frames]}
json.dump(res, open(OUT, "w"), indent=1)
print(json.dumps(res, indent=1))
