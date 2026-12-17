"""Number-cell edit, then a text-cell edit: is the second edit still committed?"""
import sys, time
from playwright.sync_api import sync_playwright
base = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(viewport={"width": 1100, "height": 1000})
    cons = []; page.on("console", lambda m: cons.append(m.type + ": " + m.text))
    page.on("pageerror", lambda e: cons.append("PAGEERROR " + str(e)))
    page.goto(base + "/"); page.wait_for_selector("#dd canvas"); time.sleep(3)
    box = page.locator("#dd").bounding_box()
    x, y = box["x"] + 160, box["y"] + 36 + 17
    page.mouse.dblclick(x, y); time.sleep(0.8)
    inp = page.locator("#portal input")
    print("int open:", inp.count(), repr(inp.input_value()) if inp.count() else None)
    page.keyboard.type("42"); time.sleep(0.4)
    print("int typed:", repr(inp.input_value()) if inp.count() else None)
    page.keyboard.press("Enter"); time.sleep(1.2)
    print("int overlay still open:", page.locator("#portal input").count(), "| edits:", page.inner_text("#dd-edits").replace("\n", " ; "))
    x, y = box["x"] + 240, box["y"] + 36 + 34 + 17
    page.mouse.dblclick(x, y); time.sleep(0.8); page.keyboard.type("TXT"); time.sleep(0.4); page.keyboard.press("Enter"); time.sleep(1.2)
    print("after str edit:", page.inner_text("#dd-edits").replace("\n", " ; "), "| data:", page.inner_text("#dd-data"))
    print("\n".join(c for c in cons if "CELL_EDITED" in c or "rror" in c or "arn" in c))
    b.close()
