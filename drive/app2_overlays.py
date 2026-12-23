import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import session, report, step, expect

base, tag = sys.argv[1], sys.argv[2]
shots = __file__.rsplit("/", 2)[0] + "/shots"

with session(base) as (page, logs):
    page.set_default_timeout(4000)
    expect.set_options(timeout=4000)
    page.goto(base + "/overlays")
    page.wait_for_load_state("networkidle")
    report(logs, "after load"); logs.clear()

    def fresh():
        page.keyboard.press("Escape"); page.keyboard.press("Escape")
        page.goto(base + "/overlays"); page.wait_for_load_state("networkidle")

    def a_select():
        page.locator("#a-open").click()
        expect(page.locator("#a-content")).to_be_visible()
        page.locator("#a-rsel").click()
        opt = page.get_by_role("option", name="r2")
        expect(opt).to_be_visible()
        page.screenshot(path=f"{shots}/app2-{tag}-A-select.png")
        opt.click()
        expect(page.locator("#picked")).to_have_text("picked: r2")
        expect(page.locator("#a-content")).to_be_visible()
    step("A1 radix select inside ui dialog picks and dialog stays", a_select); fresh()

    def a_menu():
        page.locator("#a-open").click()
        page.locator("#a-rmenu").click()
        item = page.locator("#a-rm1")
        expect(item).to_be_visible()
        item.click()
        expect(page.locator("#log")).to_contain_text("rm1")
        expect(page.locator("#a-content")).to_be_visible()
    step("A2 radix menu inside ui dialog", a_menu); fresh()

    def a_pop():
        page.locator("#a-open").click()
        page.locator("#a-rpop").click()
        inp = page.locator("#a-rpop-inp")
        expect(inp).to_be_visible()
        inp.click()
        page.keyboard.type("abc")
        expect(inp).to_have_value("abc")
        expect(page.locator("#a-content")).to_be_visible()
    step("A3 radix popover input inside ui dialog takes focus/typing", a_pop); fresh()

    def a_esc():
        page.locator("#a-open").click()
        page.locator("#a-rsel").click()
        expect(page.get_by_role("option", name="r2")).to_be_visible()
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        # Escape should close only the select
        assert page.get_by_role("option", name="r2").count() == 0, "select still open"
        expect(page.locator("#a-content")).to_be_visible()
    step("A4 Escape closes radix select only, ui dialog stays", a_esc); fresh()

    def b_select():
        page.locator("#b-open").click()
        expect(page.locator("#b-content")).to_be_visible()
        page.locator("#b-usel").click()
        opt = page.get_by_role("option", name="u2")
        expect(opt).to_be_visible()
        page.screenshot(path=f"{shots}/app2-{tag}-B-select.png")
        opt.click()
        expect(page.locator("#picked")).to_have_text("picked: u2")
        expect(page.locator("#b-content")).to_be_visible()
    step("B1 ui select inside radix dialog picks and dialog stays", b_select); fresh()

    def b_menu():
        page.locator("#b-open").click()
        page.locator("#b-umenu").click()
        item = page.locator("#b-um1")
        expect(item).to_be_visible()
        item.click()
        expect(page.locator("#log")).to_contain_text("um1")
        expect(page.locator("#b-content")).to_be_visible()
    step("B2 ui menu inside radix dialog", b_menu); fresh()

    def b_pop():
        page.locator("#b-open").click()
        page.locator("#b-upop").click()
        inp = page.locator("#b-upop-inp")
        expect(inp).to_be_visible()
        inp.click()
        page.keyboard.type("abc")
        expect(inp).to_have_value("abc")
        expect(page.locator("#b-content")).to_be_visible()
    step("B3 ui popover input inside radix dialog takes focus/typing", b_pop); fresh()

    def b_esc():
        page.locator("#b-open").click()
        page.locator("#b-usel").click()
        expect(page.get_by_role("option", name="u2")).to_be_visible()
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        assert page.get_by_role("option", name="u2").count() == 0 or not page.get_by_role("option", name="u2").is_visible(), "select still open"
        expect(page.locator("#b-content")).to_be_visible()
    step("B4 Escape closes ui select only, radix dialog stays", b_esc); fresh()

    def b_tip():
        page.locator("#b-open").click()
        page.locator("#b-tip").hover()
        tip = page.get_by_role("tooltip")
        expect(tip).to_be_visible()
        box = tip.bounding_box()
        top = page.evaluate("([x,y]) => { const e = document.elementFromPoint(x,y); return e ? (e.closest('[role=tooltip]') ? 'tooltip' : e.tagName + '.' + e.className.toString().slice(0,40)) : null }", [box["x"] + box["width"]/2, box["y"] + box["height"]/2])
        print("   element on top at tooltip center:", top)
        assert top == "tooltip", top
    step("B5 ui tooltip visible above radix dialog", b_tip); fresh()

    def c_drawer():
        page.locator("#c-open").click()
        expect(page.locator("#c-content")).to_be_visible()
        page.locator("#c-sel").click()
        page.get_by_role("option", name="d2").click()
        expect(page.locator("#picked")).to_have_text("picked: d2")
        expect(page.locator("#c-content")).to_be_visible()
        page.locator("#c-close").click()
        expect(page.locator("#c-content")).to_have_count(0)
    step("C ui select inside ui drawer", c_drawer); fresh()

    def d_tips():
        page.locator("#d1").hover()
        expect(page.get_by_text("radix tip").first).to_be_visible()
        page.mouse.move(0, 0)
        page.locator("#d2").hover()
        expect(page.get_by_text("ui tip").first).to_be_visible()
    step("D1/D2 cross tooltips", d_tips); fresh()

    def d3():
        page.locator("#d3").click()
        expect(page.locator("#d3-content")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator("#d3-content")).to_have_count(0)
    step("D3 radix dialog with ui trigger", d3); fresh()

    def d4():
        page.locator("#d4").click()
        expect(page.locator("#d4-content")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator("#d4-content")).to_have_count(0)
    step("D4 ui dialog with radix trigger", d4); fresh()

    def e():
        page.locator("#e-open").click()
        expect(page.get_by_role("alertdialog")).to_be_visible()
        page.locator("#e-yes").click()
        expect(page.locator("#log")).to_contain_text("yes")
        expect(page.get_by_role("alertdialog")).to_have_count(0)
    step("E alert dialog action", e); fresh()

    def f():
        page.locator("#f-area").click(button="right")
        page.locator("#f-ctx1").click()
        expect(page.locator("#log")).to_contain_text("ctx1")
    step("F context menu", f); fresh()

    def g():
        page.locator("#g-trigger").hover()
        expect(page.locator("#g-content")).to_be_visible()
    step("G hover card", g)

    report(logs, "end")
