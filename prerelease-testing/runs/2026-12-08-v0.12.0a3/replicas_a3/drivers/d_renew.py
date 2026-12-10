"""Renewal: short ttl/refresh/max_age; log every /_reflex/session Set-Cookie (time, name, Max-Age) and the counter for ~80 s.
usage: python d_renew.py <url> [--ignore-cert]   (server with QA_TTL=30 QA_REFRESH=10 QA_MAX_AGE=60)"""
import sys
import time

from playwright.sync_api import sync_playwright

URL = sys.argv[1]
IGN = "--ignore-cert" in sys.argv
t0 = time.time()
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--ignore-certificate-errors"] if IGN else [])
    ctx = b.new_context(ignore_https_errors=IGN)
    pg = ctx.new_page()
    cdp = ctx.new_cdp_session(pg)
    cdp.send("Network.enable")
    events = []
    reqs = {}
    cdp.on("Network.requestWillBeSent", lambda e: reqs.__setitem__(e["requestId"], e["request"]["url"]) )
    def extra(e):
        if "/_reflex/session" not in reqs.get(e["requestId"], ""):
            return
        for k, v in e.get("headers", {}).items():
            if k.lower() == "set-cookie":
                for line in v.split("\n"):
                    ma = [a.strip() for a in line.split(";") if a.strip().startswith("Max-Age")]
                    events.append(f"t={time.time()-t0:5.1f}s {line.split('=',1)[0]} {ma[0] if ma else ''}")
        for c in e.get("blockedCookies", []):
            events.append(f"t={time.time()-t0:5.1f}s BLOCKED {c.get('blockedReasons')}")
    cdp.on("Network.responseReceivedExtraInfo", extra)
    console = []
    pg.on("console", lambda m: console.append(f"t={time.time()-t0:5.1f}s [{m.type}] {m.text[:200]}"))
    pg.goto(URL)
    time.sleep(4)
    for _ in range(3):
        pg.click("#inc"); time.sleep(0.2)
    samples = []
    for i in range(17):
        time.sleep(5)
        try:
            samples.append(f"t={time.time()-t0:5.1f}s count={pg.inner_text('#count', timeout=2000)}")
        except Exception as e:
            samples.append(f"t={time.time()-t0:5.1f}s ERR {e}")
    before = pg.inner_text('#count'); pg.click('#inc'); time.sleep(1); c1 = pg.inner_text('#count')
    pg.reload(); time.sleep(4); c2 = pg.inner_text('#count')
    samples.append(f"after-renew click {before}->{c1}, after-renew reload {c2}")
    print("\n".join(events))
    print("samples:", " | ".join(samples))
    print("jar:", [(c["name"][:10], c["secure"], round(c["expires"] - time.time())) for c in ctx.cookies()])
    print("console:", [m for m in console if "Hey developer" not in m and "vite" not in m and "DevTools" not in m][:10])
    b.close()
