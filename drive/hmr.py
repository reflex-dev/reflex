import sys, time, pathlib, re
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import session, report, expect
base, src = sys.argv[1], pathlib.Path(sys.argv[2])
orig = src.read_text()
try:
    with session(base) as (page, logs):
        expect.set_options(timeout=60000)
        page.goto(base + "/"); page.wait_for_load_state("networkidle")
        page.locator("#ui-inc").click(); page.locator("#ui-inc").click()
        expect(page.locator("#count")).to_have_text("count: 2")
        logs.clear()
        t = time.time()
        # 1: text + new style value (new atomic classes must be compiled)
        src.write_text(orig.replace('rx.ui.heading("rx.ui kitchen", size="7", id="title")', 'rx.ui.heading("rx.ui kitchen EDITED", size="7", id="title", style={"letter_spacing": "7px", "color": rx.color("tomato", 10)})'))
        expect(page.locator("#title")).to_have_text("rx.ui kitchen EDITED")
        page.wait_for_timeout(1500)
        print(f"edit 1 applied in {time.time()-t:.1f}s; letter-spacing:", page.locator("#title").evaluate("e => getComputedStyle(e).letterSpacing"), "color:", page.locator("#title").evaluate("e => getComputedStyle(e).color"), "| count kept:", page.locator("#count").inner_text())
        report(logs, "after edit 1"); logs.clear()
        # 2: add a brand-new rx.ui component kind not on the page before
        t = time.time()
        src.write_text(src.read_text().replace('rx.ui.link("to plain", href="/plain", id="lnk"),', 'rx.ui.link("to plain", href="/plain", id="lnk"),\n            rx.ui.segmented_control.root(rx.ui.segmented_control.item("A", value="a"), rx.ui.segmented_control.item("B", value="b"), default_value="a", id="newseg"),\n            rx.ui.avatar(fallback="ZZ", id="newav", color_scheme="orange"),'))
        expect(page.locator("#newseg")).to_be_visible()
        page.wait_for_timeout(1500)
        print(f"edit 2 applied in {time.time()-t:.1f}s; avatar bg:", page.locator("#newav").evaluate("e => getComputedStyle(e).backgroundColor"), "seg height:", page.locator("#newseg").bounding_box()["height"])
        page.locator("#newseg input[value=b]").click(); page.wait_for_timeout(300); print("   seg checked b:", page.locator("#newseg input[value=b]").is_checked())
        report(logs, "after edit 2"); logs.clear()
        # 3: syntax-valid but StyleError edit
        t = time.time()
        src.write_text(src.read_text().replace('id="newav", color_scheme="orange")', 'id="newav", color_scheme="orange", paddng="1em")'))
        page.wait_for_timeout(8000)
        print("after StyleError edit: page title text:", page.locator("#title").inner_text()[:40], "| body text has error:", "paddng" in page.inner_text("body")[:3000])
        report(logs, "after edit 3"); logs.clear()
finally:
    src.write_text(orig)
