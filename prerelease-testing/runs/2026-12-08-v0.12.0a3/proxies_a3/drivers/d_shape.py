"""Deployment-shape check for the sessapp QA app (proxies_a3, reflex 0.12.0a3 gate).

For one page URL: session Set-Cookie headers (CDP), the cookie jar, an API route fetched from the page, an upload, a
background event, reload / navigation / back persistence, a fresh tab, and (optionally) a websocket reconnect after a
backend restart run by --restart CMD. Prints one line per check plus every >=400 response, failed request, websocket URL
and console message (minus the known-benign noise).

usage: d_shape.py <page url> <upload file> [--api BASE] [--restart CMD] [--hosts "MAP x y, MAP ..."] [--label L]
  --api BASE   origin(+backend_path) the page's own API route lives at (default: page origin)
  --restart    shell command run after the persistence checks; the page must reconnect and keep its state
"""

import argparse
import json
import subprocess
import time
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument("url")
ap.add_argument("file")
ap.add_argument("--api", default=None)
ap.add_argument("--restart", default=None)
ap.add_argument("--hosts", default=None)
ap.add_argument("--label", default="")
ap.add_argument("--shot", default=None, help="screenshot path prefix")
args = ap.parse_args()
u = urlsplit(args.url)
API = args.api or f"{u.scheme}://{u.netloc}"
NOISE = ("Hey developer", "[vite]", "DevTools", "React Router")


def wait_text(pg, sel, want=None, timeout=20):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = pg.inner_text(sel, timeout=1000)
            if want is None or last == want:
                return last
        except Exception:
            pass
        time.sleep(0.2)
    return last


res = {"label": args.label, "url": args.url}
with sync_playwright() as p:
    launch_args = ["--ignore-certificate-errors", "--no-proxy-server"]
    if args.hosts:
        launch_args.append(f"--host-resolver-rules={args.hosts}")
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=launch_args)
    ctx = b.new_context(ignore_https_errors=True)
    console, bad, failed, sockets, sess = [], [], [], [], []

    def hook(pg, tag):
        pg.on("console", lambda m: console.append(f"{tag}[{m.type}] {m.text}"))
        pg.on("pageerror", lambda e: console.append(f"{tag}[pageerror] {e}"))
        pg.on("response", lambda r: bad.append(f"{tag}{r.status} {r.request.method} {r.url}") if r.status >= 400 else None)
        pg.on("response", lambda r: sess.append(f"{tag}{r.status}") if "/_reflex/session" in r.url else None)
        pg.on("requestfailed", lambda r: failed.append(f"{tag}{r.method} {r.url} {r.failure}"))
        pg.on("websocket", lambda ws: sockets.append(f"{tag}{ws.url.split('?')[0]}"))

    pg = ctx.new_page()
    hook(pg, "")
    cdp = ctx.new_cdp_session(pg)
    cdp.send("Network.enable")
    setc, blocked = [], []

    def extra(e):
        for k, v in e.get("headers", {}).items():
            if k.lower() == "set-cookie":
                for line in v.split("\n"):
                    setc.append((line.split("=", 1)[0], [a.strip() for a in line.split(";")[1:]]))
        for c in e.get("blockedCookies", []):
            blocked.append((c.get("blockedReasons"), c.get("cookieLine", "").split("=", 1)[0]))

    cdp.on("Network.responseReceivedExtraInfo", extra)
    pg.goto(args.url)
    res["initial"] = wait_text(pg, "#count", "0")
    time.sleep(2.5)
    for _ in range(3):
        pg.click("#inc")
        time.sleep(0.2)
    res["count"] = wait_text(pg, "#count", "3", 8)
    res["set_cookie"] = setc
    res["blocked"] = blocked
    res["jar"] = [(c["name"], c["domain"], c["secure"], c["sameSite"], c.get("partitionKey")) for c in ctx.cookies()]
    res["api"] = pg.evaluate(
        """async (b) => { const out = {};
        for (const m of ["GET", "POST"]) { try { const r = await fetch(b + "/api/ctxinfo", {method: m, credentials: "include"});
          out[m] = r.status + " " + (await r.text()).slice(0, 120); } catch (e) { out[m] = "ERR " + e; } } return out; }""",
        API,
    )
    pg.set_input_files("#up1 input[type=file]", args.file)
    time.sleep(0.4)
    pg.click("#send")
    res["upload"] = wait_text(pg, "#uploaded", "hello.txt:6", 8)
    pg.click("#tick")
    res["bg_ticks"] = wait_text(pg, "#ticks", "5", 12)
    if args.shot:
        pg.screenshot(path=f"{args.shot}-before-reload.png")
    pg.reload()
    res["after_reload"] = wait_text(pg, "#count", "3", 12)
    res["ticks_after_reload"] = wait_text(pg, "#ticks", "5", 3)
    res["upload_after_reload"] = pg.inner_text("#uploaded")
    pg.click("#tolink")
    res["after_nav_other"] = wait_text(pg, "#ocount", "3", 10)
    pg.go_back()
    res["after_back"] = wait_text(pg, "#count", "3", 10)
    t2 = ctx.new_page()
    hook(t2, "tab2:")
    t2.goto(args.url)
    res["new_tab"] = wait_text(t2, "#count", "0", 15)
    time.sleep(1.5)
    t2.click("#inc")
    res["new_tab_after_inc"] = wait_text(t2, "#count", "1", 8)
    t2.close()
    if args.restart:
        store = "() => JSON.stringify(Object.entries(sessionStorage).filter(([k]) => k.startsWith('reflex')))"
        res["token_before_restart"] = pg.evaluate(store)
        n_sock = len(sockets)
        t0 = time.time()
        r = subprocess.run(args.restart, shell=True, capture_output=True, text=True, timeout=900)
        res["restart_cmd"] = f"rc={r.returncode} {time.time() - t0:.0f}s " + repr(r.stdout.strip().splitlines()[-1:])
        end = time.time() + 60
        while time.time() < end and len(sockets) <= n_sock:
            pg.wait_for_timeout(500)  # pumps Playwright events, unlike time.sleep
        res["reconnect_after_s"] = f"{time.time() - t0:.0f}"
        res["reconnected_socket"] = sockets[n_sock:][:3]
        pg.wait_for_timeout(3000)
        res["count_after_reconnect"] = pg.inner_text("#count")
        res["token_after_restart"] = pg.evaluate(store)
        pg.click("#inc")
        res["after_restart_inc"] = wait_text(pg, "#count", "4", 20)
        pg.reload()
        res["after_restart_reload"] = wait_text(pg, "#count", "4", 15)
    if args.shot:
        pg.screenshot(path=f"{args.shot}-end.png")
    res["session_post_status"] = sess
    res["sockets"] = sorted(set(sockets))
    res["bad_responses"] = [x for x in bad if "favicon" not in x]
    res["failed_requests"] = failed[:10]
    res["console"] = [m[:300] for m in console if not any(n in m for n in NOISE)]
    ctx.close()
    b.close()

for k, v in res.items():
    print(f"{k}: {v if isinstance(v, str) or v is None else json.dumps(v)}")
