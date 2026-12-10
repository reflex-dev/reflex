"""proxies_a3 VERIFIER driver (written independently of the explorer's d_shape.py).

One page URL, real Chromium. Checks, in order:
  tab1: count 0 -> 3 clicks -> 3; /_reflex/session statuses + Set-Cookie (CDP); jar; upload (expects hello.txt:6) and the
        /_upload status; reload / nav /other / back (expect 3)
  tab2 (same context, opened AFTER the cookie exists): fresh client token -> 0, inc -> 1, reload -> 1; tab1 reload -> 3
  ctx2 (second browser context, own jar): 0, inc x2 -> 2, reload -> 2, upload
  --restart CMD: runs CMD (backend restart), tab1 must reconnect with the same token and count 3, inc -> 4, reload -> 4
Prints key: value lines; every >=400 response, failed request, websocket URL, console message (React Router/vite/DevTools
noise dropped).

usage: v_drive.py <url> <upload file> [--label L] [--restart CMD] [--hosts RULES] [--no-ctx2]
"""

import argparse
import json
import subprocess
import time

from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument("url")
ap.add_argument("file")
ap.add_argument("--label", default="")
ap.add_argument("--restart", default=None)
ap.add_argument("--hosts", default=None)
ap.add_argument("--no-ctx2", action="store_true")
args = ap.parse_args()
NOISE = ("Hey developer", "[vite]", "DevTools", "React Router")
STORE = "() => JSON.stringify(Object.entries(sessionStorage).filter(([k]) => k.startsWith('reflex')))"


def text(pg, sel, want=None, timeout=15):
    end, last = time.time() + timeout, None
    while time.time() < end:
        try:
            last = pg.inner_text(sel, timeout=1000)
            if want is None or last == want:
                return last
        except Exception:
            pass
        pg.wait_for_timeout(200)
    return last


R = {"label": args.label, "url": args.url}
console, bad, failed, sockets, sess, ups, setc = [], [], [], [], [], [], []


def hook(pg, tag):
    pg.on("console", lambda m: console.append(f"{tag}[{m.type}] {m.text}"))
    pg.on("pageerror", lambda e: console.append(f"{tag}[pageerror] {e}"))

    def resp(r):
        if r.status >= 400 and "favicon" not in r.url:
            bad.append(f"{tag}{r.status} {r.request.method} {r.url}")
        if "/_reflex/session" in r.url:
            sess.append(f"{tag}{r.status}")
        if "/_upload" in r.url:
            ups.append(f"{tag}{r.status}")

    pg.on("response", resp)
    pg.on("requestfailed", lambda r: failed.append(f"{tag}{r.method} {r.url} {r.failure}"))
    pg.on("websocket", lambda ws: sockets.append(f"{tag}{ws.url.split('?')[0]}"))


def cdp_cookies(ctx, pg, tag):
    cdp = ctx.new_cdp_session(pg)
    cdp.send("Network.enable")

    def extra(e):
        for k, v in e.get("headers", {}).items():
            if k.lower() == "set-cookie":
                for line in v.split("\n"):
                    setc.append(f"{tag}{line.split('=', 1)[0]}; " + "; ".join(a.strip() for a in line.split(";")[2:]))
        for c in e.get("blockedCookies", []):
            setc.append(f"{tag}BLOCKED {c.get('blockedReasons')} {c.get('cookieLine', '').split('=', 1)[0]}")

    cdp.on("Network.responseReceivedExtraInfo", extra)


def upload(pg):
    pg.set_input_files("#up1 input[type=file]", args.file)
    pg.wait_for_timeout(400)
    pg.click("#send")
    return text(pg, "#uploaded", "hello.txt:6", 8)


with sync_playwright() as p:
    la = ["--ignore-certificate-errors", "--no-proxy-server"]
    if args.hosts:
        la.append(f"--host-resolver-rules={args.hosts}")
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=la)
    ctx = b.new_context(ignore_https_errors=True)
    pg = ctx.new_page()
    hook(pg, "")
    cdp_cookies(ctx, pg, "")
    pg.goto(args.url)
    R["initial"] = text(pg, "#count", "0")
    pg.wait_for_timeout(2500)
    for _ in range(3):
        pg.click("#inc")
        pg.wait_for_timeout(200)
    R["count"] = text(pg, "#count", "3", 8)
    R["upload"] = upload(pg)
    R["jar"] = [f"{c['name']} secure={c['secure']} sameSite={c['sameSite']} pk={c.get('partitionKey')}" for c in ctx.cookies()]
    R["token1"] = pg.evaluate(STORE)
    pg.reload()
    R["after_reload"] = text(pg, "#count", "3", 12)
    pg.click("#tolink")
    R["after_nav_other"] = text(pg, "#ocount", "3", 10)
    pg.go_back()
    R["after_back"] = text(pg, "#count", "3", 10)
    t2 = ctx.new_page()
    hook(t2, "tab2:")
    t2.goto(args.url)
    R["tab2_initial"] = text(t2, "#count", "0", 15)
    t2.wait_for_timeout(1500)
    t2.click("#inc")
    R["tab2_inc"] = text(t2, "#count", "1", 8)
    t2.reload()
    R["tab2_after_reload"] = text(t2, "#count", "1", 12)
    t2.close()
    pg.reload()
    R["tab1_reload_after_tab2"] = text(pg, "#count", "3", 12)
    if not args.no_ctx2:
        c2 = b.new_context(ignore_https_errors=True)
        q = c2.new_page()
        hook(q, "ctx2:")
        cdp_cookies(c2, q, "ctx2:")
        q.goto(args.url)
        R["ctx2_initial"] = text(q, "#count", "0", 15)
        q.wait_for_timeout(2000)
        for _ in range(2):
            q.click("#inc")
            q.wait_for_timeout(200)
        R["ctx2_count"] = text(q, "#count", "2", 8)
        R["ctx2_upload"] = upload(q)
        q.reload()
        R["ctx2_after_reload"] = text(q, "#count", "2", 12)
        R["ctx2_jar"] = [c["name"] for c in c2.cookies()]
        c2.close()
    if args.restart:
        R["token_before_restart"] = pg.evaluate(STORE)
        n = len(sockets)
        t0 = time.time()
        r = subprocess.run(args.restart, shell=True, capture_output=True, text=True, timeout=900)
        R["restart_cmd"] = f"rc={r.returncode} {time.time() - t0:.0f}s {r.stdout.strip().splitlines()[-1:]}"
        end = time.time() + 90
        while time.time() < end and len(sockets) <= n:
            pg.wait_for_timeout(500)
        R["reconnect_after_s"] = f"{time.time() - t0:.0f}"
        pg.wait_for_timeout(3000)
        R["count_after_reconnect"] = pg.inner_text("#count")
        R["token_after_restart"] = pg.evaluate(STORE)
        R["same_token"] = str(R["token_after_restart"] == R["token_before_restart"])
        pg.click("#inc")
        R["after_restart_inc"] = text(pg, "#count", "4", 20)
        pg.reload()
        R["after_restart_reload"] = text(pg, "#count", "4", 15)
    R["session_post"] = sess
    R["upload_status"] = ups
    R["set_cookie"] = setc
    R["sockets"] = sorted(set(sockets))
    R["bad_responses"] = bad
    R["failed_requests"] = failed[:10]
    R["console"] = [m[:320] for m in console if not any(x in m for x in NOISE)]
    ctx.close()
    b.close()

for k, v in R.items():
    print(f"{k}: {v if isinstance(v, str) or v is None else json.dumps(v)}")
