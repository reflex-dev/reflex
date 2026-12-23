import sys, json
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import session, report, step, expect

base, tag = sys.argv[1], sys.argv[2]
shots = __file__.rsplit("/", 2)[0] + "/shots"

with session(base) as (page, logs):
    page.set_default_timeout(4000)
    expect.set_options(timeout=4000)
    reqs = []
    page.on("request", lambda r: reqs.append(r.url))
    page.on("websocket", lambda ws: reqs.append("WS " + ws.url))

    # forms
    page.goto(base + "/forms"); page.wait_for_load_state("networkidle")
    report(logs, "forms load"); logs.clear()
    page.locator("#fa-submit").click(); page.wait_for_timeout(600)
    print("form A (rx.form + ui controls):", page.locator("#form-data").inner_text())
    page.locator("#fb-submit").click(); page.wait_for_timeout(600)
    print("form B (rx.ui.form + radix controls):", page.locator("#form-data").inner_text())

    def typing():
        inp = page.locator("#fc-inp")
        inp.click()
        page.keyboard.type("The quick brown fox jumps over", delay=5)
        expect(inp).to_have_value("The quick brown fox jumps over")
        expect(page.locator("#fc-ta")).to_have_value("The quick brown fox jumps over")
        expect(page.locator("#fc-ro")).to_have_value("The quick brown fox jumps over")
        # caret in the middle
        for _ in range(5): page.keyboard.press("ArrowLeft")
        page.keyboard.type("XYZ", delay=5)
        expect(inp).to_have_value("The quick brown fox jumps XYZover")
        page.locator("#fc-pw").click()
        page.wait_for_timeout(300)
        print("   out:", page.locator("#fc-out").inner_text()[:120])
    step("controlled input: fast typing, mid-caret insert, blur, keydown", typing)

    def debounced():
        d = page.locator("#fc-deb")
        d.fill("")
        d.press_sequentially("debounced!", delay=10)
        page.wait_for_timeout(700)
        expect(d).to_have_value("debounced!")
        expect(page.locator("#fc-inp")).to_have_value("debounced!")
    step("debounced on_change", debounced)

    def ta():
        t = page.locator("#fc-ta")
        t.fill("")
        t.press_sequentially("line1\nline2", delay=5)
        expect(t).to_have_value("line1\nline2")
    step("controlled text_area", ta)
    report(logs, "forms end"); logs.clear()

    # dyn
    page.goto(base + "/dyn"); page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)
    def dyn():
        expect(page.locator("#dyn-badge").first).to_have_text("dyn-red")
        b = page.locator("#dyn-badge").first
        print("   dyn badge class:", b.get_attribute("class"), "style:", (b.get_attribute("style") or "")[:200])
        print("   dyn badge bg:", b.evaluate("e => getComputedStyle(e).backgroundColor"), "radius:", b.evaluate("e => getComputedStyle(e).borderRadius"), "font-size:", b.evaluate("e => getComputedStyle(e).fontSize"))
        print("   dyn box text weight:", page.locator("#dyn-box p, #dyn-box span").first.evaluate("e => getComputedStyle(e).fontWeight"), "svg:", page.locator("#dyn-box svg").count())
        page.locator("#c-blue").click()
        expect(page.locator("#dyn-badge").first).to_have_text("dyn-blue")
    step("dynamic component from computed var", dyn)
    page.screenshot(path=f"{shots}/app2-{tag}-dyn.png")
    report(logs, "dyn end"); logs.clear()

    # plain (stateless page in stateful app)
    reqs.clear()
    page.goto(base + "/plain"); page.wait_for_load_state("networkidle")
    def plain():
        page.get_by_role("tab", name="T2").click()
        expect(page.get_by_text("c2", exact=True)).to_be_visible()
        page.locator("#p-toast").click()
        expect(page.get_by_text("hi from frontend")).to_be_visible()
        print("   sonner toasts:", page.locator("[data-sonner-toast]").count())
        page.locator("#p-log").click()
    step("stateless page: tabs, frontend toast", plain)
    print("   ws on plain page:", [r for r in reqs if r.startswith("WS") or "_event" in r][:3])
    report(logs, "plain end")
