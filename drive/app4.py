import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import session, report, step, expect

base, tag = sys.argv[1], sys.argv[2]
shots = __file__.rsplit("/", 2)[0] + "/shots"

with session(base) as (page, logs):
    page.set_default_timeout(4000); expect.set_options(timeout=4000)
    reqs = []
    page.on("request", lambda r: reqs.append(r.url))
    page.on("websocket", lambda ws: reqs.append("WS " + ws.url))
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.goto(base + "/"); page.wait_for_load_state("networkidle")
    report(logs, "after load"); logs.clear()
    js = [r for r in reqs if r.endswith(".js")]
    print("js requests:", len(js), "| websocket/_event:", [r for r in reqs if r.startswith("WS") or "/_event" in r])
    print("chunks mentioning socket/state/sonner/emotion:", [r.rsplit('/',1)[1] for r in js if any(k in r for k in ("socket", "state", "sonner", "emotion"))])

    def c1():
        page.locator("#inc").click(); page.locator("#inc").click()
        expect(page.locator("#cnt")).to_have_text("client count: 2")
    step("client state var", c1)
    def c2():
        page.locator("#toast").click()
        expect(page.get_by_text("frontend toast")).to_be_visible()
        print("   sonner:", page.locator("[data-sonner-toast]").count())
    step("rx.toast frontend-only", c2)
    def c2b():
        page.locator("#uitoast").click()
        expect(page.get_by_text("ui toast title")).to_be_visible()
    step("rx.ui.toast", c2b)
    def c3():
        page.locator("#clip").click(); page.wait_for_timeout(200)
        assert page.evaluate("navigator.clipboard.readText()") == "copied!"
    step("set_clipboard", c3)
    def c4():
        page.locator("#script").click(); page.wait_for_timeout(200)
        assert page.title() == "scripted", page.title()
    step("call_script", c4)
    def c5():
        page.locator("#focus").click(); page.wait_for_timeout(200)
        assert page.evaluate("document.activeElement.id") == "inp", page.evaluate("document.activeElement.id")
    step("set_focus", c5)
    def c6():
        page.locator("#setv").click(); page.wait_for_timeout(200)
        expect(page.locator("#inp")).to_have_value("set!")
    step("set_value", c6)
    def c7():
        page.locator("#scroll").click(); page.wait_for_timeout(800)
        assert page.evaluate("window.scrollY") > 500, page.evaluate("window.scrollY")
        page.evaluate("window.scrollTo(0,0)")
    step("scroll_to", c7)
    def c8():
        page.locator("#cm").click(); page.wait_for_timeout(300)
        c = page.evaluate("document.documentElement.className")
        assert "dark" in c, c
        page.locator("#cms").click(); page.wait_for_timeout(300)
        c = page.evaluate("document.documentElement.className")
        assert "light" in c, c
    step("color mode button/switch", c8)
    def c9():
        page.locator("#sel").click(); page.get_by_role("option", name="b").click()
        expect(page.locator("#sel")).to_contain_text("b")
        page.locator("#dlg").click(); expect(page.locator("#dlg-c")).to_be_visible(); page.keyboard.press("Escape")
    step("select + dialog without state", c9)
    def c10():
        page.locator("#redir").click()
        expect(page.locator("#second")).to_be_visible()
    step("redirect", c10)
    print("websocket/_event after all:", [r for r in reqs if r.startswith("WS") or "/_event" in r])
    report(logs, "end")
