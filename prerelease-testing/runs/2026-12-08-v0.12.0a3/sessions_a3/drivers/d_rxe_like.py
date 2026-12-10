"""Same-origin GET data route as reflex-enterprise's AG Grid ModelWrapper fetches it:
fetch(url, {credentials: 'include', headers: {'X-Reflex-Client-Token': <tab token>}}) (default method GET).
usage: python d_rxe_like.py <page url> <backend base> [--ignore-cert]"""
import sys
import time

from playwright.sync_api import sync_playwright

URL, B = sys.argv[1], sys.argv[2].rstrip("/")
IGN = "--ignore-cert" in sys.argv
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--ignore-certificate-errors"] if IGN else [])
    ctx = b.new_context(ignore_https_errors=IGN)
    pg = ctx.new_page()
    reqh = []
    pg.on("request", lambda r: reqh.append(r) if "rxe_like" in r.url else None)
    pg.goto(URL)
    time.sleep(5)
    pg.click("#inc"); pg.click("#inc"); time.sleep(1)
    out = pg.evaluate("""async (b) => {
        const key = Object.keys(sessionStorage).find(k => k.endsWith(":token")) || "token";
        const res = {};
        for (const m of ["GET", "POST"]) {
          const r = await fetch(b + "/api/rxe_like", {credentials: "include", method: m, headers: {"X-Reflex-Client-Token": sessionStorage.getItem(key)}});
          res[m] = r.status + " " + (await r.text()).slice(0, 120);
        }
        return res; }""", B)
    print("GET (rxe ag_grid shape):", out["GET"])
    print("POST (same route, for contrast):", out["POST"])
    for r in reqh:
        print(f"  {r.method} sent Origin header: {r.all_headers().get('origin')!r}")
    print("jar:", [(c["name"][:10], c["secure"]) for c in ctx.cookies()])
    b.close()
