import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import report
from playwright.sync_api import sync_playwright

base = sys.argv[1]
with sync_playwright() as p:
    browser = p.chromium.launch()
    for target in ("#inc", "#pop-btn"):
        for rate in (1, 4, 10):
            results = []
            for attempt in range(4):
                ctx = browser.new_context()
                page = ctx.new_page()
                # hold back every module script so the pre-hydration window is deterministic
                held = []
                released = [False]
                def make(held, released):
                    def hold(route):
                        if released[0]:
                            route.continue_()
                        else:
                            held.append(route)
                    return hold
                hold = make(held, released)
                page.route("**/assets/*.js", hold)
                cdp = ctx.new_cdp_session(page)
                cdp.send("Emulation.setCPUThrottlingRate", {"rate": rate})
                page.goto(base + "/", wait_until="commit")
                page.wait_for_selector(target, state="visible")
                page.wait_for_timeout(300)
                hydrated = page.evaluate("Object.keys(document.querySelector('#inc')).some(k => k.startsWith('__reactFiber'))")
                page.locator(target).click(no_wait_after=True)
                open_after_click = page.evaluate("document.querySelector('#pop').matches(':popover-open')")
                page.wait_for_timeout(200)
                released[0] = True
                for r in list(held):
                    try:
                        r.continue_()
                    except Exception:
                        pass
                page.wait_for_function("Object.keys(document.querySelector('#inc')).some(k => k.startsWith('__reactFiber'))", timeout=30000)
                page.wait_for_timeout(1500 * max(1, rate // 2))
                results.append((hydrated, open_after_click, page.locator("#count").inner_text(), page.evaluate("document.querySelector('#pop').matches(':popover-open')")))
                ctx.close()
            print(f"click {target} before hydration, cpu x{rate}: (hydrated_at_click, popover_open_after_click, count_at_end, popover_open_at_end) = {results}")
    browser.close()
