import sys, re
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import session, report, step, expect

base = sys.argv[1]
tag = sys.argv[2]
shots = __file__.rsplit("/", 2)[0] + "/shots"

with session(base) as (page, logs):
    page.goto(base + "/")
    page.wait_for_load_state("networkidle")
    page.screenshot(path=f"{shots}/app1-{tag}-initial.png", full_page=True)
    report(logs, "after load"); logs.clear()

    def t_inc():
        page.locator("#ui-inc").click()
        expect(page.locator("#count")).to_have_text("count: 1")
        page.locator("#radix-inc").click()
        expect(page.locator("#count")).to_have_text("count: 2")
    step("buttons increment", t_inc)

    def t_cond():
        expect(page.locator("#few")).to_be_visible()
        page.locator("#ui-inc").click()
        expect(page.locator("#callout")).to_be_visible()
    step("rx.cond swap", t_cond)

    def t_input():
        inp = page.locator("#inp")
        expect(inp).to_have_value("hello")
        inp.fill("")
        inp.press_sequentially("quick typing test", delay=10)
        expect(inp).to_have_value("quick typing test")
        expect(page.locator("#upper")).to_have_text("QUICK TYPING TEST")
    step("controlled input typing", t_input)

    def t_foreach():
        expect(page.locator("[id^=row-]")).to_have_count(3)
        page.locator("#add").click()
        expect(page.locator("[id^=row-]")).to_have_count(4)
        expect(page.locator("#tbl tbody tr")).to_have_count(4)
    step("foreach rows", t_foreach)

    def t_cycle():
        btn = page.locator("#cycle")
        w0 = btn.bounding_box()["width"]
        bg0 = btn.evaluate("e => getComputedStyle(e).backgroundColor")
        btn.click()
        page.wait_for_timeout(400)
        w1 = btn.bounding_box()["width"]
        bg1 = btn.evaluate("e => getComputedStyle(e).backgroundColor")
        print("   width", w0, "->", w1, "bg", bg0, "->", bg1)
        assert w1 == 140, w1
        assert bg0 != bg1
        expect(page.locator("#m")).to_have_text("R")
    step("state-bound color_scheme/size/style", t_cycle)

    def t_check():
        page.locator("#chk").click()
        expect(page.locator("#sw")).to_be_checked()
        page.locator("#sw").click()
        expect(page.locator("#chk")).not_to_be_checked()
    step("checkbox/switch sync", t_check)

    def t_slider():
        thumb = page.locator("#sl [role=slider]").first
        thumb.focus()
        for _ in range(5):
            page.keyboard.press("ArrowRight")
        expect(page.locator("#prog")).to_have_attribute("aria-valuenow", "45")
    step("slider keyboard -> progress", t_slider)

    def t_select():
        page.locator("#sel").click()
        page.get_by_role("option", name="cherry").click()
        expect(page.locator("#fruit")).to_have_text("fruit: cherry")
    step("select", t_select)

    def t_tabs():
        page.get_by_role("tab", name="Two").click()
        expect(page.get_by_text("second", exact=True).first).to_be_visible()
    step("tabs controlled", t_tabs)

    def t_dialog():
        page.locator("#dlg-open").click()
        expect(page.get_by_role("dialog")).to_be_visible()
        page.locator("#dlg-sel").click()
        page.get_by_role("option", name="b").click()
        expect(page.get_by_role("dialog")).to_be_visible()
        page.locator("#dlg-close").click()
        expect(page.get_by_role("dialog")).to_have_count(0)
    step("dialog + nested select", t_dialog)

    def t_menu():
        c = page.locator("#count").inner_text()
        page.locator("#menu-btn").click()
        page.locator("#menu-inc").click()
        expect(page.locator("#count")).not_to_have_text(c)
    step("dropdown menu item on_click", t_menu)

    def t_tip():
        page.locator("#tip-btn").hover()
        expect(page.get_by_role("tooltip")).to_be_visible()
    step("tooltip", t_tip)

    def t_form():
        page.locator("#f-name").fill("Ada")
        page.locator("#f-bio").fill("bio text")
        page.locator("#f-sub").click()
        page.locator("#f-submit").click()
        page.wait_for_timeout(800)
        print("   form_data:", page.locator("#form-data").inner_text())
        print("   toast:", page.locator("[data-sonner-toast]").count(), "sonner;",
              page.get_by_text("Saved").count(), "text matches")
        print("   name after reset:", repr(page.locator("#f-name").input_value()))
    step("form submit", t_form)

    def t_acc():
        page.get_by_role("button", name="First").click()
        expect(page.get_by_text("first content")).to_be_visible()
    step("accordion", t_acc)

    page.screenshot(path=f"{shots}/app1-{tag}-after.png", full_page=True)

    def t_dark():
        page.locator("button[aria-label*='olor mode' i], button[aria-label*='theme' i]").first.click()
        page.wait_for_timeout(300)
        print("   html class:", page.evaluate("document.documentElement.className"),
              "bg:", page.evaluate("getComputedStyle(document.body).backgroundColor"))
        page.screenshot(path=f"{shots}/app1-{tag}-dark.png", full_page=True)
    step("color mode toggle", t_dark)

    def t_nav():
        page.locator("#lnk").click()
        expect(page.get_by_role("heading", name="Plain")).to_be_visible()
        page.get_by_role("link", name="home").click()
        expect(page.locator("#title")).to_be_visible()
        # state survives client nav
        print("   count after nav:", page.locator("#count").inner_text())
    step("client navigation", t_nav)

    report(logs, "end")
