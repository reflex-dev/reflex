import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import report, step, expect
from playwright.sync_api import sync_playwright

base, tag = sys.argv[1], sys.argv[2]
shots = __file__.rsplit("/", 2)[0] + "/shots"

with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context()
    page = ctx.new_page()
    logs = []
    page.on("console", lambda m: logs.append((m.type, m.text)) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: logs.append(("pageerror", str(e))))
    page.set_default_timeout(5000); expect.set_options(timeout=5000)

    page.goto(base + "/"); page.wait_for_load_state("networkidle")
    report(logs, "after load"); logs.clear()

    def toast():
        page.locator("#save").click()
        expect(page.get_by_text("Profile saved")).to_be_visible()
        print("   sonner toasts:", page.locator("[data-sonner-toast]").count(), "| plain notices:", page.locator("[id^=reflex-plain-toasts] > div").count())
        page.locator("#fail").click()
        expect(page.get_by_text("Upload failed")).to_be_visible()
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=f"{shots}/app3-{tag}-toast.png")
        page.get_by_role("button", name="Undo").click(); page.wait_for_timeout(300)
        page.locator("#dismiss").click(); page.wait_for_timeout(400)
        print("   after dismiss: plain notices:", page.locator("[id^=reflex-plain-toasts] > div").count())
    step("backend toast via installed helper", toast)
    report(logs, "after toast"); logs.clear()

    def dynamic():
        d = page.locator("#dyn")
        expect(d).to_be_visible()
        print("   dyn bg:", d.evaluate("e => getComputedStyle(e).backgroundColor"), "padding:", d.evaluate("e => getComputedStyle(e).padding"))
        d.hover(); page.wait_for_timeout(200)
        print("   dyn hover bg:", d.evaluate("e => getComputedStyle(e).backgroundColor"))
    step("dynamic component with css (emotion on demand)", dynamic)
    report(logs, "after dyn"); logs.clear()
    ctx.close()

    # early click: throttle CPU so there is a real window between paint and hydration
    for rate, label in ((1, "no throttle"), (6, "6x cpu"), (20, "20x cpu")):
        ctx = browser.new_context()
        page = ctx.new_page()
        logs = []
        page.on("console", lambda m: logs.append((m.type, m.text)) if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: logs.append(("pageerror", str(e))))
        cdp = ctx.new_cdp_session(page)
        cdp.send("Emulation.setCPUThrottlingRate", {"rate": rate})
        page.goto(base + "/", wait_until="commit")
        page.wait_for_selector("#inc", state="attached")
        # click as early as the button exists, before scripts start
        hydrated_at_click = page.evaluate("!!document.querySelector('#inc') && Object.keys(document.querySelector('#inc')).some(k => k.startsWith('__reactFiber'))")
        page.locator("#inc").click(no_wait_after=True)
        pop_open_before = None
        page.locator("#pop-btn").click(no_wait_after=True)
        pop_after_click = page.evaluate("document.querySelector('#pop').matches(':popover-open')")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(2500 if rate > 1 else 1200)
        cdp.send("Emulation.setCPUThrottlingRate", {"rate": 1})
        page.wait_for_timeout(500)
        print(f"[{label}] hydrated at click: {hydrated_at_click} | count: {page.locator('#count').inner_text()!r} | doc click listeners saw: {page.evaluate('window.__docClicks')} | popover open right after click: {pop_after_click}, at end: {page.evaluate('document.querySelector(\"#pop\").matches(\":popover-open\")')}")
        report(logs, label)
        ctx.close()
    browser.close()
