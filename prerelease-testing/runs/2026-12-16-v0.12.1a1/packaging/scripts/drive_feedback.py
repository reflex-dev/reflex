"""Click Feedback, try a recording with fake media + auto-accepted tab capture, Stop & send; report console + state."""
import json, re, sys, time
from playwright.sync_api import sync_playwright
URL = sys.argv[1]; SHOT = sys.argv[2]
log = []
with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--auto-accept-this-tab-capture", "--auto-select-desktop-capture-source=Fbapp", "--enable-usermedia-screen-capturing"])
    ctx = b.new_context(permissions=["microphone"])
    pg = ctx.new_page()
    pg.on("console", lambda m: log.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: log.append(f"PAGEERROR {e}"))
    pg.on("response", lambda r: log.append(f"HTTP {r.status} {r.url}") if r.status >= 400 else None)
    pg.on("request", lambda r: log.append(f"REQ {r.method} {r.url}") if r.method == "POST" else None)
    pg.goto(URL); pg.wait_for_selector("text=Welcome to Reflex", timeout=60000); time.sleep(1.5)
    pg.click("text=Feedback"); time.sleep(3)
    pg.screenshot(path=SHOT.replace(".png", "-recording.png"))
    body = pg.inner_text("body"); log.append("BODY after click: " + body.replace("\n", " | ")[:400])
    for label in ["Stop & send", "Stop and send", "Send"]:
        loc = pg.get_by_text(label, exact=True)
        if loc.count():
            loc.first.click(); log.append(f"clicked {label}"); break
    time.sleep(5)
    pg.screenshot(path=SHOT)
    log.append("BODY end: " + pg.inner_text("body").replace("\n", " | ")[:400])
    b.close()
print("\n".join(log))
