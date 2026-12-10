"""App in a cross-site iframe with third-party cookies blocked (real Chromium setting, no script shims).
usage: d_storage_iframe.py <app url> <parent url> <block 0|1>"""
import json, sys, tempfile, time, os
from playwright.sync_api import sync_playwright
APP, PARENT, BLOCK = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
ud = tempfile.mkdtemp(prefix="ud"); os.makedirs(f"{ud}/Default")
json.dump({"profile": {"cookie_controls_mode": 1 if BLOCK else 0, "block_third_party_cookies": BLOCK}}, open(f"{ud}/Default/Preferences", "w"))
R = {}
def ftext(fr, sel, want=None, timeout=15):
    end = time.time() + timeout; last = None
    while time.time() < end:
        try:
            last = fr.inner_text(sel, timeout=1000)
            if want is None or last == want: return last
        except Exception: pass
        time.sleep(0.2)
    return last
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(ud, executable_path="/opt/pw-browsers/chromium", headless=True, ignore_https_errors=True,
        args=["--ignore-certificate-errors", "--no-proxy-server"])
    pg = ctx.new_page(); console, bad, ws = [], [], []
    pg.on("console", lambda m: console.append(f"[{m.type}] {m.text}"[:220]))
    pg.on("pageerror", lambda e: console.append(f"[pageerror] {e}"[:220]))
    pg.on("response", lambda r: bad.append(f"{r.status} {r.request.method} {r.url}") if r.status >= 400 and "favicon" not in r.url else None)
    pg.on("websocket", lambda w: ws.append(w.url.split("?")[0]))
    pg.goto(f"{PARENT}?src={APP}"); time.sleep(4)
    fr = pg.frame_locator("#app"); frame = [f for f in pg.frames if f.url.startswith(APP)]
    frame = frame[0] if frame else None
    R["frame_url"] = frame.url if frame else None
    R["storage_in_frame"] = frame.evaluate("""() => { const r = {}; for (const n of ["localStorage", "sessionStorage"]) { try { window[n].getItem("x"); r[n] = "ok"; } catch (e) { r[n] = e.name; } } return r; }""") if frame else None
    R["body_start"] = (frame.inner_text("body")[:80] if frame else None)
    R["count0"] = ftext(frame, "#count") if frame else None
    try:
        for _ in range(3): frame.click("#inc", timeout=5000); time.sleep(0.3)
        R["count_after_3"] = ftext(frame, "#count", "3")
    except Exception as e: R["count_after_3"] = f"ERR {type(e).__name__}"
    pg.reload(); time.sleep(4)
    frame = [f for f in pg.frames if f.url.startswith(APP)]; frame = frame[0] if frame else None
    R["after_parent_reload"] = ftext(frame, "#count") if frame else None
    R["websockets"] = sorted(set(ws)); R["bad"] = bad[:6]; R["console"] = [c for c in console if "React Router" not in c and "DevTools" not in c][:8]
    ctx.close()
for k, v in R.items(): print(f"{k}: {v}")
