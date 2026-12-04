"""#7583 riskier read patterns on bgapp /render2. Usage: drive_render2.py BASE OUT_JSON"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE, OUT = sys.argv[1], Path(sys.argv[2])
OUT.parent.mkdir(parents=True, exist_ok=True)
M = {"x": 0, "y": 0, "s": 0, "lst": [0], "on": 0, "z": 0, "explicit_seen_y": 0}
res = {"checks": [], "mismatches": [], "console": []}


def exp():
    x, y = M["x"], M["y"]
    return {
        "child-x": str(x), "obj-n": str(M["on"]), "obj-name": "o2", "lst0": str(M["lst"][0]), "lst-len": str(len(M["lst"])),
        "x-plus-y": str(x + y), "secret": str(M["s"] + 1),
        # explicit deps on x only: recomputed only when x changes (y read at that time)
        "explicit": str(x * 100 + M["explicit_seen_y"]),
        "uncached": str(x * 10 + y), "cond-len": "many" if len(M["lst"]) > 2 else "few",
        "foreach-idx": "".join(f"{i}:{n};" for i, n in enumerate(M["lst"])), "attr": str(x), "memo-xz": str(x + M["z"]),
    }


def dom(pg):
    d = {k: pg.locator(f"#{k}").inner_text().strip() for k in exp() if k != "attr"}
    d["attr"] = pg.locator("#attr").get_attribute("data-x")
    return d


def check(pg, label):
    time.sleep(1.2)
    e, g = exp(), dom(pg)
    bad = {k: {"exp": e[k], "got": g[k]} for k in e if e[k] != g[k]}
    if bad:
        time.sleep(2.5)
        g2 = dom(pg)
        bad = {"after_1.2s": bad, "after_3.7s": {k: {"exp": e[k], "got": g2[k]} for k in e if e[k] != g2[k]}}
        res["mismatches"].append({"step": label, **bad})
    res["checks"].append({"step": label, "ok": not bad})
    print(("OK   " if not bad else "BAD  ") + label + ("" if not bad else f" {bad}"), flush=True)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("console", lambda m: res["console"].append(f"[{m.type}] {m.text[:300]}") if m.type in ("error", "warning") else None)
    pg.goto(BASE + "/render2")
    pg.wait_for_selector("#child-x", timeout=60000)
    time.sleep(2)
    check(pg, "00_initial")

    def step(label, btn, fn):
        pg.locator(f"#btn-{btn}").dispatch_event("click")
        fn()
        check(pg, label)

    step("01_inc_x", "inc_x", lambda: M.update(x=M["x"] + 1, explicit_seen_y=M["y"]))
    step("02_inc_y (explicit_dep stays)", "inc_y", lambda: M.update(y=M["y"] + 1))
    step("03_bump_backend_secret", "bump_secret", lambda: M.update(s=M["s"] + 1))
    step("04_lst_add", "lst_add", lambda: M["lst"].append(len(M["lst"])))
    step("05_lst0_inc", "lst0_inc", lambda: M["lst"].__setitem__(0, M["lst"][0] + 1))
    step("06_lst_add_cond", "lst_add", lambda: M["lst"].append(len(M["lst"])))
    step("07_obj_inc", "obj_inc", lambda: M.update(on=M["on"] + 1))
    step("08_inc_z_child", "inc_z", lambda: M.update(z=M["z"] + 1))
    step("09_inc_x_again", "inc_x", lambda: M.update(x=M["x"] + 1, explicit_seen_y=M["y"]))
    step("10_inc_y_uncached", "inc_y", lambda: M.update(y=M["y"] + 1))
    pg.reload()
    pg.wait_for_selector("#child-x", timeout=60000)
    time.sleep(2)
    check(pg, "11_after_reload")
    b.close()
OUT.write_text(json.dumps(res, indent=1))
print("mismatches", json.dumps(res["mismatches"], indent=1))
print("console warn/error", res["console"])
