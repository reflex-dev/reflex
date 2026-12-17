"""Drive dlgapp (a2 re-verify of FINDING-004): per case open dialog, fill, act, record.

Records whether on_submit ran (log), dialog state 1.2 s after the action, the save button's DOM type,
and which console messages the case produced. Before each case the page-level "warned once" flag is
reset so the DeprecationWarning can be attributed to the case that caused it; `--once` mode instead
leaves it alone and checks the warning fires exactly once per page load.

usage: drive_dlg2.py <url> <label> <no-preference|reduce> <out.json> [case,...]
       drive_dlg2.py <url> <label> <motion> <out.json> --once
"""
import json
import sys
import time

from playwright.sync_api import sync_playwright

url, label, motion, out = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
ONCE = len(sys.argv) > 5 and sys.argv[5] == "--once"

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
    ("I2-enter", "I2", "ivy2", "enter", "#name-I2"),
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
    ("Q-enter", "Q", "quinn", "enter", "#name-Q"),
    ("Q2-untyped-save-with-onclick", "Q2", "quin2", "click", "#save-Q2"),
    ("Q2-enter", "Q2", "quin2", "enter", "#name-Q2"),
    ("Q2-click-cancel", "Q2", "quin2", "click", "#cancel-Q2"),
    ("S-memo-btn-untyped", "S", "sam", "click", "#save-S"),
    ("S2-memo-btn-typed", "S2", "sam2", "click", "#save-S2"),
    ("R1-dialog-in-memo", "R1", "rita", "click", "#save-R1"),
    ("R2-dialog-in-foreach", "R2", "rob", "click", "#save-R2"),
    ("R3-component-state", "R3", "ron", "click", "#save-R3"),
    ("T1-direct-cancel-empty-required", "T1", None, "click", "#cancel-T1"),
    ("T1-save-empty-required", "T1", None, "click", "#save-T1"),
    ("T2-onclick-cancel-empty-required", "T2", None, "click", "#cancel-T2"),
    ("T2-onclick-cancel-filled", "T2", "tom2", "click", "#cancel-T2"),
    ("T2-enter-empty-required", "T2", None, "enter", "#name-T2"),
    ("T2-save-empty-required", "T2", None, "click", "#save-T2"),
    ("T2-save-filled", "T2", "tom2", "click", "#save-T2"),
    ("T3-nested-cancel-empty-required", "T3", None, "click", "#cancel-T3"),
    ("T4-onclick-untyped-save-empty-required", "T4", None, "click", "#save-T4"),
    ("T4-onclick-untyped-save-filled", "T4", "tom4", "click", "#save-T4"),
    ("U-type-button-onclick", "U", "uma", "click", "#save-U"),
    ("U-enter", "U", "uma", "enter", "#name-U"),
    ("V-alert-untyped-nested-hstack", "V", "vic", "click", "#save-V"),
    ("V-alert-enter", "V", "vic", "enter", "#name-V"),
    ("V2-alert-untyped-onclick", "V2", "vic2", "click", "#save-V2"),
    ("V2-alert-enter", "V2", "vic2", "enter", "#name-V2"),
    ("W-el-button-untyped-onclick", "W", "wes", "click", "#save-W"),
]
ONCE_CASES = ["Q2-untyped-save-with-onclick", "I2-onclick+untyped", "V-alert-untyped-nested-hstack", "Q-untyped-nested-in-hstack"]

results = []
console = []
cur = {"msgs": None}


def on_console(m):
    if m.type == "debug":
        return
    line = f"{m.type}: {m.text}"
    console.append(line)
    if cur["msgs"] is not None:
        cur["msgs"].append(line)


def run_case(page, case, sc, fill, action, target, reset_flag=True):
    if reset_flag:
        page.evaluate("globalThis.__reflexWarnedUntypedSubmit = undefined")
    page.click("#clear")
    page.wait_for_function("document.querySelector('#log').innerText.trim() === ''")
    page.click(f"#open-{sc}")
    page.wait_for_selector(f"#content-{sc}", state="visible")
    time.sleep(0.4)
    if fill is not None:
        page.fill(f"#name-{sc}", fill)
    tgt = page.locator(target)
    dom = tgt.evaluate(
        "e => { const b = e.closest('button,input'); return b ? {attrType: b.getAttribute('type'), effType: b.type,"
        " wrapper: b.parentElement.tagName + (b.parentElement.getAttribute('type') ? '[type=' + b.parentElement.getAttribute('type') + ']' : '')} : null }"
    )
    cur["msgs"] = []
    if action == "click":
        page.click(target)
    else:
        page.press(target, "Enter")
    time.sleep(1.2)
    msgs, cur["msgs"] = cur["msgs"], None
    still_open = page.locator(f"#content-{sc}").is_visible()
    validity = val_after = None
    if still_open:
        validity = page.evaluate(f"document.querySelector('#name-{sc}')?.validationMessage")
        val_after = page.input_value(f"#name-{sc}")
    log = page.inner_text("#log").strip().splitlines()
    r = {"case": case, "submitted": any(l.startswith(f"submit:{sc}:") for l in log), "dialog_open_after": still_open,
         "log": log, "validation": validity, "value_if_open": val_after, "dom": dom,
         "deprecation_warns": sum("DeprecationWarning: A button without a type" in m for m in msgs),
         "msgs": msgs}
    if case == "L-reset_on_submit":
        if not still_open:
            page.click("#open-L")
        page.wait_for_selector("#content-L", state="visible")
        r["reopened_value"] = page.input_value("#name-L")
    for _ in range(3):
        if page.locator(f"#content-{sc}").is_visible():
            page.keyboard.press("Escape")
            time.sleep(0.6)
    return r


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(reduced_motion=motion)
    page = ctx.new_page()
    page.on("console", on_console)
    page.on("pageerror", lambda e: console.append(f"PAGEERROR: {e}"))
    page.on("response", lambda r: r.status >= 400 and console.append(f"HTTP {r.status} {r.url}"))
    page.goto(url)
    page.wait_for_selector("#clear")
    time.sleep(2)
    bycase = {c[0]: c for c in CASES}
    if ONCE:
        # Two page loads; in each, four different untyped submissions without resetting the flag.
        for load in range(2):
            if load:
                page.reload()
                page.wait_for_selector("#clear")
                time.sleep(2)
            for name in ONCE_CASES:
                r = run_case(page, *bycase[name], reset_flag=False)
                r["load"] = load
                results.append(r)
                print(json.dumps({k: r[k] for k in ("load", "case", "submitted", "dialog_open_after", "deprecation_warns")}))
    else:
        only = set(sys.argv[5].split(",")) if len(sys.argv) > 5 else None
        for c in CASES:
            if only and c[0] not in only:
                continue
            r = run_case(page, *c)
            results.append(r)
            print(json.dumps({k: v for k, v in r.items() if k != "msgs"}))
    b.close()
json.dump({"label": label, "motion": motion, "once": ONCE, "results": results, "console": console}, open(out, "w"), indent=1)
print("CONSOLE (all, deduped):", *sorted(set(console)), sep="\n  ")
