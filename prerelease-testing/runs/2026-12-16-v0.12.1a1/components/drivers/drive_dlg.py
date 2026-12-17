"""Drive dlgapp: per case open dialog, fill, act, record (handler ran? dialog open? log)."""
import json, sys, time
from playwright.sync_api import sync_playwright

url, label, motion, out = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]

CASES = [
    # (case, scenario, fill, action, target)
    ("A-click-submit", "A", "alice", "click", "#save-A"),
    ("A-click-cancel", "A", "alice", "click", "#cancel-A"),
    ("A-enter", "A", "alice", "enter", "#name-A"),
    ("B-click-untyped-save", "B", "bob", "click", "#save-B"),
    ("B-enter", "B", "bob", "enter", "#name-B"),
    ("C-click-save", "C", "carol", "click", "#save-C"),
    ("C-click-cancel", "C", "carol", "click", "#cancel-C"),
    ("C-enter", "C", "carol", "enter", "#name-C"),
    ("D-click-save-empty-required", "D", None, "click", "#save-D"),
    ("D-click-save-filled", "D", "dave", "click", "#save-D"),
    ("E-click-untyped-empty-required", "E", None, "click", "#save-E"),
    ("E-click-untyped-filled", "E", "eve", "click", "#save-E"),
    ("F-alert-untyped-action", "F", "frank", "click", "#save-F"),
    ("F-alert-enter", "F", "frank", "enter", "#name-F"),
    ("F-alert-cancel", "F", "frank", "click", "#cancel-F"),
    ("G-alert-typed-action", "G", "gina", "click", "#save-G"),
    ("G-alert-enter", "G", "gina", "enter", "#name-G"),
    ("H-el-button-untyped", "H", "hal", "click", "#save-H"),
    ("H2-el-button-typed", "H2", "hal2", "click", "#save-H2"),
    ("I-onclick+typed", "I", "ivy", "click", "#save-I"),
    ("I2-onclick+untyped", "I2", "ivy2", "click", "#save-I2"),
    ("J-icon-svg-click", "J", "jay", "click", "#icon-J"),
    ("K-input-submit", "K", "kim", "click", "#save-K"),
    ("L-reset_on_submit", "L", "lee", "click", "#save-L"),
    ("M-controlled", "M", "max", "click", "#save-M"),
    ("N-form-attr-typed", "N", "ned", "click", "#save-N"),
    ("N2-form-attr-untyped", "N2", "ned2", "click", "#save-N2"),
    ("O-submitter-value", "O", "oz", "click", "#save-O"),
    ("P-submit-outside-close", "P", "pat", "click", "#save-P"),
    ("P-untyped-close-in-form", "P", "pat", "click", "#cancel-P"),
    ("Q-untyped-nested-in-hstack", "Q", "quinn", "click", "#save-Q"),
    ("Q2-untyped-save-with-onclick", "Q2", "quin2", "click", "#save-Q2"),
    ("Q2-enter", "Q2", "quin2", "enter", "#name-Q2"),
    ("S-memo-btn-untyped", "S", "sam", "click", "#save-S"),
    ("S2-memo-btn-typed", "S2", "sam2", "click", "#save-S2"),
    ("R1-dialog-in-memo", "R1", "rita", "click", "#save-R1"),
    ("R2-dialog-in-foreach", "R2", "rob", "click", "#save-R2"),
    ("R3-component-state", "R3", "ron", "click", "#save-R3"),
]

results = []
console = []
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(reduced_motion=motion)
    page = ctx.new_page()
    page.on("console", lambda m: console.append(f"{m.type}: {m.text}"))
    page.on("pageerror", lambda e: console.append(f"PAGEERROR: {e}"))
    page.on("response", lambda r: r.status >= 400 and console.append(f"HTTP {r.status} {r.url}"))
    page.goto(url)
    page.wait_for_selector("#clear")
    time.sleep(2)
    only = set(sys.argv[5].split(",")) if len(sys.argv) > 5 else None
    for case, sc, fill, action, target in CASES:
        if only and case not in only:
            continue
        page.click("#clear")
        page.wait_for_function("document.querySelector('#log').innerText.trim() === ''")
        page.click(f"#open-{sc}")
        page.wait_for_selector(f"#content-{sc}", state="visible")
        time.sleep(0.4)
        if fill is not None:
            page.fill(f"#name-{sc}", fill)
        if action == "click":
            page.click(target)
        else:
            page.press(target, "Enter")
        time.sleep(1.2)
        still_open = page.locator(f"#content-{sc}").is_visible()
        validity = None
        val_after = None
        if still_open:
            validity = page.evaluate(f"document.querySelector('#name-{sc}')?.validationMessage")
            val_after = page.input_value(f"#name-{sc}")
        log = page.inner_text("#log").strip().splitlines()
        r = {"case": case, "dialog_open_after": still_open, "log": log, "validation": validity, "value_if_open": val_after}
        if case == "L-reset_on_submit":
            page.click("#open-L") if not still_open else None
            page.wait_for_selector("#content-L", state="visible")
            r["reopened_value"] = page.input_value("#name-L")
        if case == "M-controlled" and still_open:
            pass
        results.append(r)
        print(json.dumps(r))
        # close if still open
        for _ in range(3):
            if page.locator(f"#content-{sc}").is_visible():
                page.keyboard.press("Escape")
                time.sleep(0.6)
    b.close()
json.dump({"label": label, "motion": motion, "results": results, "console": console}, open(out, "w"), indent=1)
print("CONSOLE:", *console, sep="\n  ")
