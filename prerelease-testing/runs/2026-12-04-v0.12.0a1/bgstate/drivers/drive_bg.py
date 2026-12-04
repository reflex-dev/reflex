"""Drive bgapp '/' in Chromium. Usage: drive_bg.py BASE OUT_JSON SHOTDIR"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE, OUT, SHOTS = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
SHOTS.mkdir(parents=True, exist_ok=True)
OUT.parent.mkdir(parents=True, exist_ok=True)
res = {"steps": {}, "console": [], "pageerrors": [], "failed": []}


def txt(page, id_):
    loc = page.locator(f"#{id_}")
    return loc.inner_text() if loc.count() else None


def log_lines(page):
    return [t for t in page.locator("#log > *").all_inner_texts()]


def toasts(page):
    return page.locator("[data-sonner-toast]").all_inner_texts()


def wait_for(page, pred, timeout=15):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if pred():
                return round(time.time() - t0, 2)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.1)
    return None


def click(page, label):
    page.locator(f"#btn-{label}").dispatch_event("click")  # toasts at the top can cover buttons


def snap(page, ids):
    return {i: txt(page, i) for i in ids}


IDS = ["progress", "progress2", "counter", "other", "items", "ip-n", "ip-tags", "ip-items", "ip-nested", "ip-bits", "ip-text", "ip-bg", "r", "note", "mix", "mix-err", "p", "c-err", "shared", "cs-one", "cs-two"]

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context()
    page = ctx.new_page()
    page.on("console", lambda m: res["console"].append(f"[{m.type}] {m.text[:400]}"))
    page.on("pageerror", lambda e: res["pageerrors"].append(str(e)[:400]))
    page.on("requestfailed", lambda r: res["failed"].append(f"{r.url} {r.failure}"))
    page.on("response", lambda r: res["failed"].append(f"HTTP {r.status} {r.url}") if r.status >= 400 else None)
    page.goto(BASE + "/")
    page.wait_for_selector("#counter", timeout=60000)
    wait_for(page, lambda: txt(page, "counter") == "0", 30)
    time.sleep(1.0)
    S = res["steps"]

    # 1 progress loop: sample intermediate values
    click(page, "progress_loop")
    seen = []
    t0 = time.time()
    while time.time() - t0 < 4:
        v = txt(page, "progress")
        if not seen or seen[-1] != v:
            seen.append(v)
        if v == "5":
            break
        time.sleep(0.05)
    S["progress_loop"] = {"seen": seen, "final": txt(page, "progress")}

    # 2 probe outside
    click(page, "clear_log")
    time.sleep(0.5)
    click(page, "probe_outside")
    wait_for(page, lambda: any(l.startswith("after:") for l in log_lines(page)))
    S["probe_outside"] = {"log": log_lines(page), "snap": snap(page, ["counter", "items", "other"])}
    page.screenshot(path=str(SHOTS / "02_probe_outside.png"), full_page=True)

    # 3 uncaught write / append
    click(page, "clear_log")
    time.sleep(0.5)
    n_console = len(res["console"])
    click(page, "uncaught_write")
    time.sleep(2.5)
    S["uncaught_write"] = {"snap": snap(page, ["counter"]), "toasts": toasts(page), "console": res["console"][n_console:]}
    page.screenshot(path=str(SHOTS / "03_uncaught_write.png"), full_page=True)
    n_console = len(res["console"])
    click(page, "uncaught_append")
    time.sleep(2.5)
    S["uncaught_append"] = {"snap": snap(page, ["items"]), "toasts": toasts(page), "console": res["console"][n_console:]}
    page.screenshot(path=str(SHOTS / "04_uncaught_append.png"), full_page=True)

    # 4 get_state flow
    click(page, "clear_log")
    time.sleep(0.5)
    click(page, "get_state_flow")
    wait_for(page, lambda: any(l.startswith("Other.value") for l in log_lines(page)))
    S["get_state_flow"] = {"log": log_lines(page), "snap": snap(page, ["other", "counter"])}

    # 5 await fg
    click(page, "clear_log")
    time.sleep(0.5)
    n_console = len(res["console"])
    t_before = len(toasts(page))
    click(page, "await_fg")
    wait_for(page, lambda: any(l.startswith("counter ") for l in log_lines(page)))
    time.sleep(1.5)
    S["await_fg"] = {"log": log_lines(page), "snap": snap(page, ["counter", "progress"]), "toasts": toasts(page), "console": res["console"][n_console:]}
    page.screenshot(path=str(SHOTS / "05_await_fg.png"), full_page=True)

    # 6 yield events
    c0 = txt(page, "counter")
    click(page, "yield_events")
    wait_for(page, lambda: "yield_events done" in log_lines(page))
    time.sleep(0.8)
    S["yield_events"] = {"counter_before": c0, "counter_after": txt(page, "counter"), "toasts": toasts(page)}

    # 7 concurrency: 5 bg tasks x 20 + 20 user clicks
    click(page, "reset_counter")
    wait_for(page, lambda: txt(page, "counter") == "0")
    click(page, "spawn_many")
    for _ in range(20):
        click(page, "fg_inc")
        time.sleep(0.02)
    wait_for(page, lambda: txt(page, "counter") == "120", 20)
    time.sleep(1.0)
    S["concurrency"] = {"counter": txt(page, "counter"), "expected": "120"}

    # 8 in-place ops
    click(page, "ip_fg")
    time.sleep(1.0)
    click(page, "ip_alias")
    time.sleep(1.0)
    click(page, "ip_bg")
    time.sleep(1.5)
    S["inplace"] = snap(page, ["ip-n", "ip-tags", "ip-items", "ip-nested", "ip-bits", "ip-text", "ip-bg"])

    # 9 raise after change
    n_console = len(res["console"])
    click(page, "change_then_raise")
    time.sleep(1.5)
    S["raise"] = {"snap": snap(page, ["r", "note"]), "toasts": toasts(page), "console": res["console"][n_console:]}
    page.screenshot(path=str(SHOTS / "09_raise.png"), full_page=True)

    # 10 mixin / parent override
    click(page, "mix_work")
    click(page, "child_go")
    time.sleep(1.5)
    S["override"] = snap(page, ["mix", "mix-err", "p", "c-err"])

    # 11 component state bg
    click(page, "cs-one")  # id btn-cs-one
    time.sleep(1.0)
    S["component_state"] = snap(page, ["cs-one", "cs-two"])

    # 12 shared state across two tabs
    page2 = ctx.new_page()
    page2.on("console", lambda m: res["console"].append(f"[tab2 {m.type}] {m.text[:400]}"))
    page2.goto(BASE + "/")
    page2.wait_for_selector("#counter", timeout=60000)
    time.sleep(1.5)
    click(page, "join")
    click(page2, "join")
    time.sleep(1.0)
    base_sh = int(txt(page, "shared") or 0)
    click(page, "shared_bg")
    wait_for(page2, lambda: txt(page2, "shared") == str(base_sh + 3), 8)
    sh1 = (txt(page, "shared"), txt(page2, "shared"))
    click(page2, "shared_bg")
    wait_for(page, lambda: txt(page, "shared") == str(base_sh + 6), 8)
    S["shared"] = {"base": base_sh, "after_tab1_bg": sh1, "after_tab2_bg": (txt(page, "shared"), txt(page2, "shared"))}
    page2.close()

    # 13 reload: state persisted? (raise change kept after reload)
    page.reload()
    page.wait_for_selector("#counter", timeout=60000)
    time.sleep(2.0)
    S["after_reload"] = snap(page, IDS)

    # 14 long task: navigate away mid-task, come back
    click(page, "long_task")
    time.sleep(1.2)
    pre = txt(page, "progress2")
    page.goto("about:blank")
    time.sleep(7.5)
    page.goto(BASE + "/")
    page.wait_for_selector("#counter", timeout=60000)
    time.sleep(2.0)
    S["long_task_navaway"] = {"before_leave": pre, "after_return": txt(page, "progress2"), "expected": "24"}
    page.screenshot(path=str(SHOTS / "14_final.png"), full_page=True)
    S["final"] = snap(page, IDS)
    b.close()

OUT.write_text(json.dumps(res, indent=1))
print(json.dumps(res["steps"], indent=1))
print("pageerrors", res["pageerrors"])
print("failed", res["failed"])
print("console (non-debug):", [c for c in res["console"] if not c.startswith("[debug]")])
