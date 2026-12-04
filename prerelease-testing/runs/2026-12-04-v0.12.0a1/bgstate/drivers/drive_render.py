"""#7583 stale-UI hunt on bgapp /render: after every mutation compare every DOM read-out with the model.
Usage: drive_render.py BASE OUT_JSON SHOTDIR"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE, OUT, SHOTS = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
SHOTS.mkdir(parents=True, exist_ok=True)
OUT.parent.mkdir(parents=True, exist_ok=True)
res = {"checks": [], "mismatches": [], "console": [], "pageerrors": [], "failed": [], "dispatch": {}}

M = {"a": 0, "b": 0, "c": "x", "rows": [["r0", 0], ["r1", 0]], "k": [1], "objn": 0, "d": 0, "e": 0, "cs": 0}


def expected():
    a, b = M["a"], M["b"]
    rows = "".join(f"{n}={v};" for n, v in M["rows"])
    return {
        "a": str(a), "b": str(b), "c": M["c"], "fstr": f"fstr a={a};b={b}", "tostr": str(a),
        "ab": str(a + b), "ab2": str(2 * (a + b)), "rows-total": str(sum(v for _, v in M["rows"])),
        "cond": "big" if a > 2 else "small", "match": {"x": "X", "y": "Y"}.get(M["c"], "other"),
        "rows": rows, "memo-rows": rows, "nested": json.dumps({"k": M["k"]}, separators=(",", ":")),
        "obj": json.dumps({"name": "o", "n": M["objn"]}, separators=(",", ":")), "memo": f"memo-a:{a}",
        "d": str(M["d"]), "apd": str(a + M["d"]), "e": str(M["e"]), "epa": str(a + M["e"]), "cs": str(M["cs"]),
        "loading": "idle",
    }


def dom(page):
    return {k: page.locator(f"#{k}").inner_text().strip() for k in expected()}


def check(page, label, settle=1.2):
    time.sleep(settle)
    exp, got = expected(), dom(page)
    bad = {k: {"exp": exp[k], "got": got[k]} for k in exp if exp[k] != got[k]}
    if bad:
        # give it more time: is it slow or stale?
        time.sleep(2.5)
        got2 = dom(page)
        bad2 = {k: {"exp": exp[k], "got": got2[k]} for k in exp if exp[k] != got2[k]}
        res["mismatches"].append({"step": label, "after_1.2s": bad, "after_3.7s": bad2})
        page.screenshot(path=str(SHOTS / f"mismatch_{label}.png"), full_page=True)
    res["checks"].append({"step": label, "ok": not bad})
    print(("OK   " if not bad else "BAD  ") + label + ("" if not bad else f" {bad}"), flush=True)


def click(page, label):
    page.locator(f"#btn-{label}").dispatch_event("click")


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    page = b.new_page()
    page.on("console", lambda m: res["console"].append(f"[{m.type}] {m.text[:300]}"))
    page.on("pageerror", lambda e: res["pageerrors"].append(str(e)[:400]))
    page.on("response", lambda r: res["failed"].append(f"HTTP {r.status} {r.url}") if r.status >= 400 else None)
    page.goto(BASE + "/render")
    page.wait_for_selector("#a", timeout=60000)
    time.sleep(2)
    check(page, "00_initial")

    def step(label, btn, fn, n=1):
        for _ in range(n):
            click(page, btn)
            fn()
            time.sleep(0.15)
        check(page, label)

    step("01_inc_a", "inc_a", lambda: M.update(a=M["a"] + 1))
    step("02_inc_b", "inc_b", lambda: M.update(b=M["b"] + 1))
    step("03_cycle_c", "cycle_c", lambda: M.update(c={"x": "y", "y": "z", "z": "x"}[M["c"]]))
    step("04_bump_row0", "bump_row0", lambda: M["rows"][0].__setitem__(1, M["rows"][0][1] + 1))
    step("05_add_row", "add_row", lambda: M["rows"].append([f"r{len(M['rows'])}", 5]))
    step("06_nested_append", "nested_append", lambda: M["k"].append(len(M["k"]) + 1))
    step("07_obj_bump", "obj_bump", lambda: M.update(objn=M["objn"] + 1))
    step("08_inc_d_substate", "inc_d", lambda: M.update(d=M["d"] + 1))
    step("09_inc_e_other_state", "inc_e", lambda: M.update(e=M["e"] + 1))
    step("10_inc_a_x2_cond", "inc_a", lambda: M.update(a=M["a"] + 1), n=2)
    step("11_cycle_c_to_z", "cycle_c", lambda: M.update(c={"x": "y", "y": "z", "z": "x"}[M["c"]]))

    def bgall():
        M.update(a=M["a"] + 1, objn=M["objn"] + 1, d=M["d"] + 1)
        M["rows"][1][1] += 2

    step("12_bg_bump_all", "bg_bump_all", bgall)
    step("13_client_state", "cs_set", lambda: M.update(cs=7))
    step("14_inc_a_after_cs", "inc_a", lambda: M.update(a=M["a"] + 1))
    # rapid fire: 10 clicks across fields
    for i in range(5):
        click(page, "inc_a"); M["a"] += 1
        click(page, "bump_row0"); M["rows"][0][1] += 1
    check(page, "15_rapid_mixed", settle=2.0)

    # dispatch_value: speculative update then backend overwrite
    seen = []
    click(page, "dispatch_a")
    t0 = time.time()
    while time.time() - t0 < 2.0:
        v = page.locator("#a").inner_text()
        if not seen or seen[-1][1] != v:
            seen.append((round(time.time() - t0, 3), v))
        time.sleep(0.01)
    M["a"] = 5
    res["dispatch"]["a"] = seen
    check(page, "16_dispatch_a", settle=0.5)
    seen = []
    click(page, "dispatch_loading")
    t0 = time.time()
    while time.time() - t0 < 2.5:
        v = page.locator("#loading").inner_text()
        if not seen or seen[-1][1] != v:
            seen.append((round(time.time() - t0, 3), v))
        time.sleep(0.01)
    res["dispatch"]["loading"] = seen
    check(page, "17_dispatch_loading_done", settle=0.5)
    # reload: hydrate gives same values
    page.reload()
    page.wait_for_selector("#a", timeout=60000)
    time.sleep(2.0)
    M["cs"] = 0  # client state is not persisted
    check(page, "18_after_reload")
    page.screenshot(path=str(SHOTS / "render_final.png"), full_page=True)
    b.close()

OUT.write_text(json.dumps(res, indent=1))
print("mismatches:", json.dumps(res["mismatches"], indent=1))
print("dispatch:", res["dispatch"])
print("pageerrors", res["pageerrors"], "failed", res["failed"])
print("console non-benign:", [c for c in res["console"] if "Hey developer" not in c and "React DevTools" not in c and "[vite]" not in c])
