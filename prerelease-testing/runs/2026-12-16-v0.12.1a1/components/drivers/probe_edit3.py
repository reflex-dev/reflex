import sys, time
from playwright.sync_api import sync_playwright
base = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(viewport={"width": 1100, "height": 1000})
    cons = []; page.on("console", lambda m: cons.append(m.type + ": " + m.text))
    page.goto(base + "/"); page.wait_for_selector("#dd canvas"); time.sleep(3)
    box = page.locator("#dd").bounding_box()
    for variant in ["enter-open", "enter-open-selectall", "dbl-selectall"]:
        row = {"enter-open": 1, "enter-open-selectall": 3, "dbl-selectall": 4}[variant]
        x, y = box["x"] + 240, box["y"] + 36 + 34 * row + 17
        if variant.startswith("enter"):
            page.mouse.click(x, y); time.sleep(0.3); page.keyboard.press("Enter")
        else:
            page.mouse.dblclick(x, y)
        time.sleep(0.8)
        ta = page.locator("#portal textarea")
        v0 = ta.input_value() if ta.count() else None
        if "selectall" in variant:
            page.keyboard.press("ControlOrMeta+a"); time.sleep(0.2)
        v1 = ta.input_value() if ta.count() else None
        page.keyboard.type("V" + str(row)); time.sleep(0.4)
        v2 = ta.input_value() if ta.count() else None
        page.keyboard.press("Enter"); time.sleep(1.2)
        print(variant, "open:", repr(v0), "after-selall:", repr(v1), "after-type:", repr(v2), "| overlay still open:", page.locator("#portal textarea").count())
    print("edits:", page.inner_text("#dd-edits").replace("\n", " ; "))
    print("\n".join(c for c in cons if "CELL_EDITED" in c or "rror" in c))
    b.close()
