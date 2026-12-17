"""Drive mixapp in Chromium: usage drive_mix.py <url> <label> <outdir>. Prints JSON results."""
import json, re, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

URL, LABEL, OUT = sys.argv[1].rstrip("/"), sys.argv[2], Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
BENIGN = [r"Hey developer.*HydrateFallback", r"reactrouter\.com/start/framework", r"\[vite\] (connecting|connected)", r"React DevTools", r"favicon\.ico"]
res, console, errors, bad = {}, [], [], []

def chk(name, fn):
    try:
        v = fn()
        res[name] = "pass" if v in (True, None) else f"fail: {v}"
    except Exception as e:  # noqa: BLE001
        res[name] = f"fail: {type(e).__name__}: {str(e).splitlines()[0][:200]}"

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(accept_downloads=True)
    pg = ctx.new_page()
    pg.on("console", lambda m: console.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") and not any(re.search(x, m.text) for x in BENIGN) else None)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("requestfailed", lambda r: bad.append(f"FAILED {r.url} {r.failure}"))
    pg.on("response", lambda r: bad.append(f"{r.status} {r.url}") if r.status >= 400 and "favicon" not in r.url else None)
    pg.goto(URL + "/")
    chk("render", lambda: pg.wait_for_selector("#hd", timeout=60000) and None)
    pg.wait_for_function("() => document.querySelector('#cmtext') && document.querySelector('#cmtext').textContent.length > 0", timeout=30000)
    time.sleep(1.5)  # hydration / websocket
    def colormode():
        before = pg.inner_text("#cmtext"); cls0 = pg.evaluate("document.documentElement.className")
        pg.click("#cm"); pg.wait_for_function(f"() => document.querySelector('#cmtext').textContent !== {json.dumps(before)}", timeout=5000)
        cls1 = pg.evaluate("document.documentElement.className")
        res["colormode_detail"] = f"{before}->{pg.inner_text('#cmtext')} html.class {cls0!r}->{cls1!r}"
        pg.click("#cm"); pg.wait_for_function(f"() => document.querySelector('#cmtext').textContent === {json.dumps(before)}", timeout=5000)
    chk("color_mode_toggle", colormode)
    def dialog_submit():
        pg.click("#opendlg"); pg.fill("#nameinput", "alice"); pg.click("#savebtn")
        pg.wait_for_function("() => document.querySelector('#submitted').textContent === 'alice'", timeout=5000)
        pg.wait_for_selector("#nameinput", state="detached", timeout=5000)
    chk("dialog_close_submits_form", dialog_submit)
    def dialog_invalid():
        pg.click("#opendlg"); pg.click("#savebtn"); time.sleep(0.8)
        open_ = pg.is_visible("#nameinput")
        res["dialog_invalid_detail"] = f"dialog open after Save with empty required field: {open_}"
        pg.keyboard.press("Escape"); pg.wait_for_selector("#nameinput", state="detached", timeout=5000)
        return True if open_ else "dialog closed with invalid form"
    chk("dialog_invalid_stays_open", dialog_invalid)
    def dialog_cancel():
        pg.click("#opendlg"); pg.fill("#nameinput", "bob"); pg.click("#cancelbtn")
        pg.wait_for_selector("#nameinput", state="detached", timeout=5000); time.sleep(0.5)
        return True if pg.inner_text("#submitted") == "alice" else f"submitted={pg.inner_text('#submitted')}"
    chk("dialog_cancel_no_submit", dialog_cancel)
    def alert():
        pg.click("#openalert"); pg.click("#yesbtn")
        pg.wait_for_function("() => document.querySelector('#alertdone').textContent === '1'", timeout=5000)
    chk("alert_dialog_action", alert)
    def toasts():
        pg.click("#ctoast"); pg.wait_for_selector("text=client toast", timeout=5000)
        pg.click("#stoast"); pg.wait_for_selector("text=server toast", timeout=5000)
        pg.click("#utoast"); pg.wait_for_selector("text=updated title", timeout=5000)
        parent = pg.evaluate("(() => { const t = document.querySelector('[data-sonner-toaster]'); return t ? (t.closest('section') || t).parentElement.tagName : null })()")
        res["toaster_parent"] = parent
        n = pg.locator("[data-sonner-toast]").count(); res["toast_count_after_update"] = n
        pg.screenshot(path=str(OUT / f"{LABEL}-toasts.png"))
    chk("toasts", toasts)
    def editor():
        c = pg.locator("canvas[data-testid='data-grid-canvas']")
        c.wait_for(timeout=10000); box = c.bounding_box()
        pg.mouse.click(box["x"] + 40, box["y"] + 34 + 17)
        pg.wait_for_function("() => document.querySelector('#cell').textContent.length > 0", timeout=5000)
        res["cell"] = pg.inner_text("#cell")
    chk("data_editor_click", editor)
    def plotly():
        pg.wait_for_selector(".js-plotly-plot .bars path", timeout=20000)
        res["plotly_bars"] = pg.locator(".js-plotly-plot .bars path").count()
    chk("plotly_renders", plotly)
    def upload():
        pg.set_input_files("#up input[type=file]", files=[{"name": "f.txt", "mimeType": "text/plain", "buffer": b"12345"}])
        pg.click("#upbtn"); pg.wait_for_function("() => document.querySelector('#uploaded').textContent === 'f.txt:5'", timeout=10000)
    chk("upload", upload)
    def download():
        with pg.expect_download(timeout=10000) as d:
            pg.click("#dlbtn")
        dl = d.value; path = OUT / f"{LABEL}-download.csv"; dl.save_as(path)
        body = path.read_text()
        return True if dl.suggested_filename == "d.csv" and body == "hello,download" else f"{dl.suggested_filename} {body!r}"
    chk("download", download)
    def nav():
        pg.click("#tolink"); pg.wait_for_selector("#otherp", timeout=10000)
        pg.go_back(); pg.wait_for_selector("#hd", timeout=10000)
        pg.goto(URL + "/other"); pg.wait_for_selector("#otherp", timeout=20000)
    chk("navigation", nav)
    pg.goto(URL + "/"); pg.wait_for_selector("#hd", timeout=20000); time.sleep(1)
    pg.screenshot(path=str(OUT / f"{LABEL}-final.png"))
    b.close()
res["console"] = console; res["pageerrors"] = errors; res["bad_requests"] = bad
res["summary"] = f"{sum(1 for k,v in res.items() if v == 'pass')}/{sum(1 for v in res.values() if isinstance(v,str) and (v=='pass' or v.startswith('fail')))}"
(OUT / f"{LABEL}.json").write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
