import sys, time, json
from playwright.sync_api import sync_playwright
url = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(); page.goto(url); page.wait_for_selector("#clear"); time.sleep(2)
    out = {}
    for sc, ids in [("A",["cancel-A","save-A"]),("B",["save-B"]),("E",["save-E"]),("F",["cancel-F","save-F"]),("H",["save-H"]),("I2",["save-I2"]),("N2",["save-N2"]),("P",["cancel-P"])]:
        page.click(f"#open-{sc}"); page.wait_for_selector(f"#content-{sc}", state="visible"); time.sleep(0.3)
        for i in ids:
            out[i] = page.evaluate(f"(() => {{const e=document.getElementById('{i}'); return [e.getAttribute('type'), e.type]}})()")
        page.keyboard.press("Escape"); time.sleep(0.6)
    print(json.dumps(out))
    b.close()
