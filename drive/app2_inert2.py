import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import session, report, step, expect
base = sys.argv[1]
with session(base) as (page, logs):
    page.set_default_timeout(4000)
    page.goto(base + "/overlays"); page.wait_for_load_state("networkidle")
    page.locator("#a-open").click()
    page.locator("#a-rsel").click()
    page.wait_for_timeout(500)
    page.evaluate("""() => { window.__ev = []; for (const t of ['pointerdown','pointerup','click','focusin','focusout','keydown']) document.addEventListener(t, e => window.__ev.push(t + ':' + (e.target.getAttribute && (e.target.getAttribute('role') || e.target.id || e.target.tagName)) + (e.defaultPrevented ? '(dp)' : '')), true); }""")
    opt = page.get_by_role("option", name="r2")
    opt.hover(); page.wait_for_timeout(200)
    print("highlighted after hover:", opt.get_attribute("data-highlighted"), "active:", page.evaluate("document.activeElement.outerHTML.slice(0,120)"))
    opt.click(); page.wait_for_timeout(500)
    print("events:", page.evaluate("window.__ev"))
    print("option still there:", page.get_by_role("option", name="r2").count(), "dialog:", page.locator("#a-content").count(), "trigger text:", page.locator("#a-rsel").inner_text(), "picked:", page.locator("#picked").inner_text())
    # keyboard path
    page.keyboard.press("ArrowDown"); page.keyboard.press("Enter"); page.wait_for_timeout(400)
    print("after keyboard: options:", page.get_by_role("option").count(), "trigger:", page.locator("#a-rsel").inner_text(), "picked:", page.locator("#picked").inner_text(), "active:", page.evaluate("document.activeElement.outerHTML.slice(0,120)"))
    report(logs)
