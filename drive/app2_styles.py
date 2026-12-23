import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import session, report, step, expect

base, tag = sys.argv[1], sys.argv[2]
shots = __file__.rsplit("/", 2)[0] + "/shots"
cs = lambda page, sel, prop: page.locator(sel).evaluate(f"e => getComputedStyle(e).{prop}")

with session(base) as (page, logs):
    page.set_default_timeout(4000)
    expect.set_options(timeout=4000)
    page.goto(base + "/styles"); page.wait_for_load_state("networkidle")
    report(logs, "after load"); logs.clear()
    page.screenshot(path=f"{shots}/app2-{tag}-styles.png", full_page=True)

    print("dyn ui bg (red):", cs(page, "#s-dyn-ui", "backgroundColor"), "| dyn radix bg:", cs(page, "#s-dyn-radix", "backgroundColor"))
    page.locator("#c-blue").click(); page.wait_for_timeout(400)
    print("dyn ui bg (blue):", cs(page, "#s-dyn-ui", "backgroundColor"), "| dyn radix bg:", cs(page, "#s-dyn-radix", "backgroundColor"))
    print("nested theme btn bg (blue):", cs(page, "#s-nested-btn", "backgroundColor"))
    page.locator("#c-crimson").click(); page.wait_for_timeout(400)
    print("dyn ui bg (crimson):", cs(page, "#s-dyn-ui", "backgroundColor"), "| dyn radix bg:", cs(page, "#s-dyn-radix", "backgroundColor"), "| literal crimson:", cs(page, "#s-lit", "backgroundColor"))
    print("nested theme btn bg (crimson):", cs(page, "#s-nested-btn", "backgroundColor"))
    print("color_mode_cond light:", cs(page, "#s-cmc", "backgroundColor"))
    print("forced dark card bg:", cs(page, "#s-dark-card", "backgroundColor"), "text:", cs(page, "#s-dark-text", "color"))
    print("app style ui btn text-transform:", cs(page, "#s-app-style", "textTransform"), "| radix btn:", cs(page, "#s-app-style-radix", "textTransform"))
    print("font ui text:", cs(page, "#s-font", "fontFamily")[:40], "| radix text:", cs(page, "#s-font-radix", "fontFamily")[:40])
    print("ui btn default bg:", cs(page, "#c-red", "backgroundColor"), "radius:", cs(page, "#c-red", "borderRadius"), "| radix btn bg:", cs(page, "#s-app-style-radix", "backgroundColor"), "radius:", cs(page, "#s-app-style-radix", "borderRadius"))
    print("tw btn padding-left:", cs(page, "#s-tw", "paddingLeft"))
    print("responsive width @1280:", page.locator("#s-resp").bounding_box()["width"])
    page.set_viewport_size({"width": 400, "height": 800}); page.wait_for_timeout(200)
    print("responsive width @400:", page.locator("#s-resp").bounding_box()["width"], "flex dir:", cs(page, "#s-flex", "flexDirection"))
    page.set_viewport_size({"width": 1280, "height": 800})
    print("disabled before:", page.locator("#s-dis").is_disabled(), "skeleton child visible:", cs(page, "#s-skel-child", "visibility"))
    page.locator("#flag").click(); page.wait_for_timeout(400)
    print("disabled after flag:", page.locator("#s-dis").is_disabled(), "loading btn disabled:", page.locator("#s-load").is_disabled(), "spinner in btn:", page.locator("#s-load svg, #s-load [role=progressbar], #s-load span").count())
    page.locator("#s-hover").hover(); page.wait_for_timeout(200)
    print("hover color with flag:", cs(page, "#s-hover", "color"))
    # dark mode via emulation
    page.emulate_media(color_scheme="dark"); page.wait_for_timeout(300)
    print("color_mode_cond dark(emulated system):", cs(page, "#s-cmc", "backgroundColor"), "html class:", page.evaluate("document.documentElement.className"))
    page.screenshot(path=f"{shots}/app2-{tag}-styles-after.png", full_page=True)
    report(logs, "end")
