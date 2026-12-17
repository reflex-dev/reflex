import sys, time, json
from playwright.sync_api import sync_playwright
base = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(viewport={"width": 1100, "height": 1000})
    cons=[]; page.on("console", lambda m: cons.append(m.type+": "+m.text)); page.on("pageerror", lambda e: cons.append("PAGEERROR "+str(e))); page.on("websocket", lambda ws: ws.on("framesent", lambda f: cons.append("WS> "+str(f)[:300])));
    page.goto(base + "/"); page.wait_for_selector("#dd canvas"); time.sleep(3)
    box = page.locator("#dd").bounding_box()
    for name, (cx, r, txt) in {"int": (160, 0, "42"), "str": (240, 1, "hello")}.items():
        x, y = box["x"] + cx, box["y"] + 36 + 34 * r + 17
        page.mouse.click(x, y); time.sleep(0.3); page.keyboard.press("Enter"); time.sleep(0.8)
        print(name, "portal:", page.evaluate("(() => {const p=document.getElementById('portal'); return [p.children.length, p.querySelectorAll('input,textarea').length, document.activeElement.tagName]})()"))
        page.keyboard.press("ControlOrMeta+a"); page.keyboard.type(txt); page.keyboard.press("Enter"); time.sleep(1.2)
        print(name, "edits:", page.inner_text("#dd-edits"), "| data:", page.inner_text("#dd-data"))
    x, y = box["x"] + 60, box["y"] + 36 + 34 * 2 + 17
    page.mouse.click(x, y); time.sleep(0.3); page.keyboard.press("Enter"); time.sleep(0.8)
    print("dd portal:", page.evaluate("(() => {const p=document.getElementById('portal'); return [p.children.length, p.innerText, p.innerHTML.length]})()"))
    page.keyboard.type("false"); time.sleep(0.5); page.keyboard.press("Enter"); time.sleep(1.2)
    print("dd edits:", page.inner_text("#dd-edits"), "| data:", page.inner_text("#dd-data"))
    page.screenshot(path=sys.argv[2])
    print("\n".join(c for c in cons if "Hey dev" not in c and "vite" not in c))
    b.close()
