"""bgapp /extra: yield inside `async with self`, raise inside the lock, the docs' page-close recipe, a private-state bg task
writing a linked SharedState. Usage: drive_extra.py BASE OUT_JSON"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE, OUT = sys.argv[1], Path(sys.argv[2])
OUT.parent.mkdir(parents=True, exist_ok=True)
res = {"console": []}


def t(pg, i):
    return pg.locator(f"#{i}").inner_text()


def click(pg, label):
    pg.locator(f"#btn-{label}").dispatch_event("click")


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_context().new_page()
    pg.on("console", lambda m: res["console"].append(f"[{m.type}] {m.text[:300]}") if m.type in ("error", "warning") else None)
    pg.goto(BASE + "/extra")
    pg.wait_for_selector("#x-n", timeout=60000)
    time.sleep(2)
    click(pg, "yield_inside_lock")
    time.sleep(1.5)
    click(pg, "raise_inside_lock")
    time.sleep(1.5)
    res["lock"] = {"n": t(pg, "x-n"), "log": pg.locator("#x-log > *").all_inner_texts(), "toasts": pg.locator("[data-sonner-toast]").all_inner_texts()}
    # shared from private bg, second tab linked
    pg2 = b.new_context().new_page()
    pg2.goto(BASE + "/extra")
    pg2.wait_for_selector("#x-n", timeout=60000)
    time.sleep(2)
    click(pg, "join")
    click(pg2, "join")
    time.sleep(1.0)
    base = int(t(pg, "shared"))
    click(pg, "bump_shared_from_private")
    time.sleep(1.5)
    res["shared_from_private"] = {"base": base, "tab1": t(pg, "shared"), "tab2": t(pg2, "shared"), "log": pg.locator("#x-log > *").all_inner_texts()[-1:]}
    # docs recipe: start loop in tab2, then close tab2
    click(pg2, "doc_loop")
    time.sleep(2.0)
    res["doc_loop_before_close"] = t(pg2, "x-loops")
    pg2.context.close()
    time.sleep(4.0)
    b.close()
OUT.write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
