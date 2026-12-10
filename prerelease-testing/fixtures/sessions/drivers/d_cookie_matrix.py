"""Cookie matrix: for one page URL, record the exact Set-Cookie headers of /_reflex/session, CDP-blocked cookies, the jar,
state continuity across reload / new tab / navigation, an upload, and which session id the backend sees for a GET and a
POST from the page.  usage: python d_cookie_matrix.py <page url> <backend base> <upload file> [--ignore-cert]"""
import json
import sys
import time

from playwright.sync_api import sync_playwright

URL, BACKEND, FILE = sys.argv[1:4]
IGN = "--ignore-cert" in sys.argv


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


with sync_playwright() as p:
    args = ["--ignore-certificate-errors"] if IGN else []
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=args)
    ctx = b.new_context(ignore_https_errors=IGN)
    console, bad = [], []
    pg = ctx.new_page()
    pg.on("console", lambda m: console.append(f"[{m.type}] {m.text}"))
    pg.on("response", lambda r: bad.append(f"{r.status} {r.request.method} {r.url}") if r.status >= 400 else None)
    cdp = ctx.new_cdp_session(pg)
    cdp.send("Network.enable")
    setc, blocked = [], []

    def extra(e):
        h = e.get("headers", {})
        for k, v in h.items():
            if k.lower() == "set-cookie":
                for line in v.split("\n"):
                    name = line.split("=", 1)[0]
                    attrs = [a.strip() for a in line.split(";")[1:]]
                    setc.append((name, attrs))
        for c in e.get("blockedCookies", []):
            blocked.append((c.get("blockedReasons"), c.get("cookieLine", "").split("=", 1)[0]))

    cdp.on("Network.responseReceivedExtraInfo", extra)
    pg.goto(URL)
    wait_text(pg, "#count", "0")
    time.sleep(2.5)
    for _ in range(3):
        pg.click("#inc"); time.sleep(0.2)
    print("count:", wait_text(pg, "#count", "3", 8))
    print("set-cookie:", json.dumps(setc))
    print("blocked:", blocked)
    print("jar:", [(c["name"], c["domain"], c["secure"], c["sameSite"], c.get("partitionKey")) for c in ctx.cookies()])
    who = pg.evaluate("""async (b) => { const out = {};
        for (const m of ["GET", "POST"]) { try { const r = await fetch(b + "/api/ctxinfo", {method: m, credentials: "include"});
          out[m] = r.status + " " + (await r.text()); } catch (e) { out[m] = "ERR " + e; } } return out; }""", BACKEND)
    print("ctxinfo from page:", who)
    pg.set_input_files("#up1 input[type=file]", FILE); time.sleep(0.4); pg.click("#send"); time.sleep(3)
    print("upload:", repr(pg.inner_text("#uploaded")))
    pg.reload(); print("after reload:", wait_text(pg, "#count", "3", 10))
    pg.click("#tolink"); print("after nav /other:", wait_text(pg, "#ocount", "3", 10))
    pg.go_back(); print("after back:", wait_text(pg, "#count", "3", 10))
    t2 = ctx.new_page(); t2.goto(URL); print("new tab count (fresh tab state expected 0):", wait_text(t2, "#count", "0", 15))
    t2.click("#inc"); time.sleep(1); print("new tab after inc:", t2.inner_text("#count"))
    print("bad responses:", [x for x in bad if "favicon" not in x])
    print("console:", [m[:250] for m in console if "Hey developer" not in m and "vite" not in m and "DevTools" not in m])
    ctx.close()
    b.close()
