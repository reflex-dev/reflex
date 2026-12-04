"""Drive the graph probe app: radix form primitives (A, B TypedDict), plain form C, toasts, plotly, data_editor.

Usage: drive_graph.py <url> <outdir> <tag>
"""

import json
import sys
import time
from pathlib import Path

assert "/envs/driver/" in sys.executable, sys.executable
from playwright.sync_api import sync_playwright

url, outdir, tag = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
outdir.mkdir(parents=True, exist_ok=True)
res = {"tag": tag, "checks": {}, "console": [], "failed": [], "pageerrors": []}


def check(name, ok, detail=""):
    res["checks"][name] = {"ok": bool(ok), "detail": detail}
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text[:300]}"))
    pg.on("pageerror", lambda e: res["pageerrors"].append(str(e)[:300]))
    pg.on("requestfailed", lambda r: res["failed"].append(f"{r.url} {r.failure}"))
    pg.on("response", lambda r: r.status >= 400 and res["failed"].append(f"{r.status} {r.url}"))
    pg.goto(url, timeout=120000)
    pg.wait_for_selector("text=graph probe", timeout=120000)
    time.sleep(3)
    for f in "ab":
        if f == "b" and pg.locator("input[placeholder=email-b]").count() == 0:
            check("form_b", True, "SKIPPED: form B disabled (QA_GRAPH_TYPED=0)")
            continue
        pg.fill(f"input[placeholder=email-{f}]", f"{f}@x.io")
        pg.fill(f"input[placeholder=msg-{f}]", f"hello {f}")
        names = pg.eval_on_selector(f"input[placeholder=email-{f}]", "e => [e.name, e.id]")
        res[f"dom_{f}"] = names
        pg.click(f"#submit-{f}")
        time.sleep(1.5)
        txt = pg.inner_text(f"#{f}-result")
        check(f"form_{f}", txt == json.dumps({"email": f"{f}@x.io", "msg": f"hello {f}"}, sort_keys=True), f"{txt!r} dom(name,id)={names}")
    pg.fill("input[placeholder=email-c]", "c@x.io")
    pg.fill("input[placeholder=msg-c]", "hello c")
    pg.click("#submit-c")
    time.sleep(1.5)
    txt = pg.inner_text("#c-result")
    check("form_c", txt == json.dumps({"email": "c@x.io", "msg": "hello c"}, sort_keys=True), repr(txt))
    pg.click("#toast-btn")
    try:
        pg.wait_for_selector("text=qa toast hello", timeout=5000)
        check("toast_show", True)
    except Exception as e:
        check("toast_show", False, str(e)[:100])
    pg.click("#dismiss-btn")
    time.sleep(1.5)
    check("toast_dismiss", pg.locator("text=qa toast hello").count() == 0, f"count={pg.locator('text=qa toast hello').count()}")
    pg.click("#toast-action-btn")
    try:
        pg.wait_for_selector("text=Undo", timeout=5000)
        bg = pg.eval_on_selector("[data-sonner-toast] button[data-button]:has-text('Undo')", "e => getComputedStyle(e).backgroundColor")
        check("toast_action_style", bg == "rgb(255, 0, 0)", f"bg={bg}")
    except Exception as e:
        check("toast_action_style", False, str(e)[:160])
    try:
        pg.wait_for_selector("#plot-box .js-plotly-plot .main-svg", timeout=20000)
        title = pg.locator("#plot-box .gtitle").first.text_content(timeout=5000)
        npts = pg.locator("#plot-box .scatterlayer .point").count()
        check("plotly", title == "QA plotly title" and npts == 3, f"title={title!r} points={npts}")
        res["plotly_version"] = pg.evaluate("() => (window.Plotly && window.Plotly.version) || null")
    except Exception as e:
        check("plotly", False, str(e)[:160])
    try:
        pg.wait_for_selector("#editor-box canvas", timeout=20000)
        box = pg.locator("#editor-box canvas").first.bounding_box()
        check("data_editor", box is not None and box["width"] > 100, f"canvas={box}")
        # edit cell (row 0, col Name): double click then type
        pg.mouse.dblclick(box["x"] + 60, box["y"] + 36 + 17)
        time.sleep(0.5)
        pg.keyboard.type("zed")
        pg.keyboard.press("Enter")
        time.sleep(1.5)
        check("data_editor_edit", pg.inner_text("#edits") == "1", f"edits={pg.inner_text('#edits')}")
    except Exception as e:
        check("data_editor", False, str(e)[:160])
    pg.screenshot(path=str(outdir / f"{tag}.png"), full_page=True)
    b.close()

(outdir / f"{tag}.json").write_text(json.dumps(res, indent=1))
bad = [c for c in res["console"] if c.startswith(("error", "warning"))]
print(f"== {tag}: pass={sum(v['ok'] for v in res['checks'].values())} fail={sum(not v['ok'] for v in res['checks'].values())} console_err_warn={len(bad)} pageerrors={len(res['pageerrors'])} failed={len(res['failed'])}")
for c in bad + res["pageerrors"] + res["failed"]:
    print("  ", c[:250])
