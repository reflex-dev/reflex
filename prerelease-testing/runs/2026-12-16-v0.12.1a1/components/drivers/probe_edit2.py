import sys, time
from playwright.sync_api import sync_playwright
base, shot = sys.argv[1], sys.argv[2]
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(viewport={"width": 1100, "height": 1000})
    cons = []; page.on("console", lambda m: cons.append(m.type + ": " + m.text))
    page.goto(base + "/"); page.wait_for_selector("#dd canvas"); time.sleep(3)
    box = page.locator("#dd").bounding_box()
    x, y = box["x"] + 240, box["y"] + 36 + 34 * 1 + 17
    page.mouse.dblclick(x, y); time.sleep(0.8)
    ta = page.locator("#portal textarea")
    print("textarea before:", ta.input_value())
    page.keyboard.type("XYZ"); time.sleep(0.5)
    print("textarea after type:", ta.input_value())
    page.screenshot(path=shot)
    page.keyboard.press("Enter"); time.sleep(1.2)
    print("edits:", page.inner_text("#dd-edits"))
    # variant: type-to-edit
    x, y = box["x"] + 240, box["y"] + 36 + 34 * 3 + 17
    page.mouse.click(x, y); time.sleep(0.3); page.keyboard.type("Q"); time.sleep(0.5)
    print("type-to-edit textarea:", page.locator("#portal textarea").input_value() if page.locator("#portal textarea").count() else None)
    page.keyboard.press("Enter"); time.sleep(1.2)
    print("edits2:", page.inner_text("#dd-edits"))
    print("\n".join(c for c in cons if "CELL_EDITED" in c or "error" in c.lower()))
    b.close()
