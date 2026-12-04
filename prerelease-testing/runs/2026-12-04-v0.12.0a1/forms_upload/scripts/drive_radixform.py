"""Drive radixform. usage: drive_radixform.py <url> <out.json> <shot>"""
import json, sys, time
from playwright.sync_api import sync_playwright

url, out, shot = sys.argv[1:]
res = {"console": []}
JS_BOXES = """() => Object.fromEntries([...document.querySelectorAll('[id^=box_]')].map(b => {
  const r = b.getBoundingClientRect();
  const root = b.firstElementChild;
  return [b.id, {box_h: Math.round(r.height), root_display: root ? getComputedStyle(root).display : null,
                 root_class: root ? root.className : null, input_display: b.querySelector('input') ? getComputedStyle(b.querySelector('input')).display : null}];
}))"""
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text[:300]}"))
    pg.on("pageerror", lambda e: res["console"].append(f"pageerror: {e}"))
    pg.goto(url)
    pg.wait_for_function("document.querySelector('#count')?.textContent === '0'", timeout=180000)
    time.sleep(2)
    if pg.locator("#ctrl_form").count():
        res["ctrl_form_html"] = pg.inner_html("#ctrl_form")[:3000]
        res["nested_inputs"] = pg.evaluate("() => document.querySelectorAll('#ctrl_form input input, #ctrl_form textarea textarea, #ctrl_form input textarea, #ctrl_form textarea input').length")
        pg.click("#submit_ctrl")
        pg.wait_for_function("document.querySelector('#count').textContent === '1'", timeout=20000)
        res["ctrl_payload"] = json.loads(pg.inner_text("#got"))
    res["boxes_before"] = pg.evaluate(JS_BOXES)
    pg.screenshot(path=f"{shot}_before.png", full_page=True)
    pg.click("#toggle")
    time.sleep(1)
    res["boxes_after_toggle"] = pg.evaluate(JS_BOXES)
    pg.screenshot(path=f"{shot}_after_toggle.png", full_page=True)
    if pg.locator("#dlg_open").count():
        pg.click("#dlg_open")
        time.sleep(1)
        res["dialog_open_visible"] = pg.locator("#dlg_content").is_visible()
        res["dialog_text"] = pg.inner_text("#dlg_content") if res["dialog_open_visible"] else None
        pg.screenshot(path=f"{shot}_dialog.png", full_page=True)
        if res["dialog_open_visible"]:
            pg.click("#dlg_close")
            time.sleep(0.5)
            res["dialog_closed"] = not pg.locator("#dlg_content").is_visible()
    res["avatar_imgs"] = pg.evaluate("() => [...document.querySelectorAll('#avatar img, img')].map(i => ({alt: i.getAttribute('alt'), cls: i.className}))")
    res["avatar_html"] = pg.evaluate("() => document.querySelector('#avatar')?.outerHTML?.slice(0, 600)")
    b.close()
json.dump(res, open(out, "w"), indent=1)
print(json.dumps(res, indent=1)[:8000])
