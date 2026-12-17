"""H1/H2 on the hc app. argv: base log broken_file"""
import sys, time, re
from playwright.sync_api import sync_playwright
BASE, LOG, BF = sys.argv[1:4]
def hyd(page):
    page.wait_for_selector("#hydrated", timeout=60000); time.sleep(2)
def n(pat): return len(re.findall(pat, open(LOG, errors="replace").read()))
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page()
    # H2: client-side navigation to a route whose computed var raises
    page.goto(BASE + "/item/1"); hyd(page)
    print("H2 full load /item/1:", page.locator("#hydrated").inner_text(), page.locator("#item_name").inner_text())
    page.click("#nav-itembad"); time.sleep(3)
    print("H2 after client nav:", page.url.replace(BASE, ""), "hydrated=", page.locator("#hydrated").inner_text(), "item_name=", page.locator("#item_name").inner_text())
    page.goto(BASE + "/item/bad"); hyd(page)
    print("H2 full load /item/bad: hydrated=", page.locator("#hydrated").inner_text(), "item_name=", repr(page.locator("#item_name").inner_text()))
    # H1: three independent raising vars, one full load
    open(BF, "w").write("async,other,sync")
    h0 = n(r"HCHANDLER #"); log0 = len(open(LOG, errors="replace").read())
    page.goto(BASE + "/"); hyd(page)
    new = open(LOG, errors="replace").read()[log0:]
    print("H1 one full load with async, sync, other raising: hydrated=", page.locator("#hydrated").inner_text(),
          "handler calls=", n(r"HCHANDLER #") - h0, {k: new.count(f"{k}-broken") for k in ("async", "sync", "other")})
    open(BF, "w").write("")
    b.close()
