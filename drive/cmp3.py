import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import session, report, expect
shots = __file__.rsplit("/", 2)[0] + "/shots"
for name, base in (("app3-radix", "http://localhost:8104"), ("app3-migrated", "http://localhost:8106")):
    with session(base) as (page, logs):
        page.set_viewport_size({"width": 900, "height": 520})
        page.goto(base + "/"); page.wait_for_load_state("networkidle")
        page.locator("#save").click(); page.wait_for_timeout(700)
        page.screenshot(path=f"{shots}/{name}.png")
        m = lambda sel: page.locator(sel).evaluate("e => { const s = getComputedStyle(e); const r = e.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height), s.backgroundColor, s.fontSize, s.fontFamily.slice(0,24)] }")
        print(name, "title", m("#title"), "inc", m("#inc"), "count", m("#count"))
        print("   sonner:", page.locator("[data-sonner-toast]").count(), "plain:", page.locator("[id^=reflex-plain-toasts] > div").count())
        js = page.evaluate("performance.getEntriesByType('resource').filter(r => r.name.endsWith('.js')).reduce((a, r) => a + r.encodedBodySize, 0)")
        css = page.evaluate("performance.getEntriesByType('resource').filter(r => r.name.endsWith('.css')).reduce((a, r) => a + r.encodedBodySize, 0)")
        print("   transferred js bytes:", js, "css bytes:", css)
        report(logs, name)
