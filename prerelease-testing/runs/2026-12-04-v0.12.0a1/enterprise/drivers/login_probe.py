"""OIDC login probe against the fixture vauth app + mock IdP (8638): /vault -> /login -> IdP -> callback -> /vault.
Records every request/response on the app and IdP, console errors, cookies. Then: add click, logout, cookie-sync statuses.
Usage: driver/bin/python -I login_probe.py <base_url> <label>  -> out/login-<label>.json, shots/login-<label>-*.png"""
import json, os, sys, time
from playwright.sync_api import sync_playwright

assert "/envs/driver/" in sys.executable, sys.executable
U, L = sys.argv[1].rstrip("/"), sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "..", "out"); SHOTS = os.path.join(HERE, "..", "shots")
IDP = "http://localhost:8638"
ev = []
T0 = time.time()
_ap = ev.append
class _E(list):
    pass
res = {"label": L}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context()
    pg = ctx.new_page()
    pg.on("console", lambda m: _ap([round(time.time()-T0,1), "console", m.type, m.text[:300]]) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: _ap([round(time.time()-T0,1), "pageerror", str(e)[:300]]))
    pg.on("requestfailed", lambda r: _ap([round(time.time()-T0,1), "reqfailed", r.method, r.url[:160], r.failure]))
    pg.on("response", lambda r: _ap([round(time.time()-T0,1), "resp", r.status, r.request.method, r.url[:160]]) if ("_reflex" in r.url or "8638" in r.url or "callback" in r.url or r.status >= 400) else None)
    pg.on("framenavigated", lambda f: _ap([round(time.time()-T0,1), "nav", f.url[:160]]) if f == pg.main_frame else None)
    pg.goto(U + "/vault")
    t0 = time.time()
    while time.time() - t0 < 40 and "/login" not in pg.url:
        time.sleep(0.5)
    res["at_login"] = pg.url
    pg.get_by_role("button", name="Login with Generic").click(timeout=30000)
    pg.wait_for_url(IDP + "/oauth2/authorize**", timeout=30000)
    pg.fill("#subject-input", "alice")
    pg.get_by_role("button", name="Authorize", exact=True).click()
    ok = False
    t0 = time.time()
    while time.time() - t0 < 45:
        try:
            if pg.evaluate("location.pathname") == "/vault" and pg.inner_text("#who", timeout=500) == "alice":
                ok = True; break
        except Exception:
            pass
        time.sleep(0.5)
    res["login_ok"] = ok; res["login_done_t"] = round(time.time() - T0, 1); res["url_after_login"] = pg.url; res["login_secs"] = round(time.time() - t0, 1)
    pg.screenshot(path=f"{SHOTS}/login-{L}-after-login.png")
    try:
        res["who_text"] = pg.inner_text("#who", timeout=1000)
    except Exception as e:
        res["who_text"] = f"<{type(e).__name__}>"
    if ok:
        pg.click("#add"); time.sleep(1.5)
        res["clicks_after_add"] = pg.inner_text("#clicks")
        pg.reload(); time.sleep(4)
        res["who_after_reload"] = pg.inner_text("#who") if pg.locator("#who").count() else None
        res["url_after_reload"] = pg.url
        pg.click("#logout"); time.sleep(4)
        res["url_after_logout"] = pg.url
    res["cookies"] = [{k: c[k] for k in ("name", "domain", "httpOnly", "sameSite")} for c in ctx.cookies()]
    b.close()
res["events"] = ev
json.dump(res, open(f"{OUT}/login-{L}.json", "w"), indent=1)
for k, v in res.items():
    if k != "events":
        print(k, "=", v)
for e in ev:
    if e[1] != "resp" or e[2] >= 300 or "sync" in e[4] or "callback" in e[4] or "token" in e[4] or "vault" in e[4]:
        print("  ", e)
