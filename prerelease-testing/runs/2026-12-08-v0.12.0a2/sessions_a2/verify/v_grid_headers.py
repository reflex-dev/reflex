"""Log the real headers (all_headers, incl. Cookie/Origin) of rxe's abstract-wrapper-data GET. usage: v_grid_headers.py <base>"""
import sys, time
from playwright.sync_api import sync_playwright
U = sys.argv[1].rstrip("/")
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context(); pg = ctx.new_page(); reqs = []
    pg.on("request", lambda r: reqs.append(r))
    pg.goto(U + "/"); time.sleep(5)
    pg.goto(U + "/model"); time.sleep(15)
    for r in reqs:
        if "wrapper-data" in r.url:
            h = r.all_headers(); resp = r.response()
            print(resp.status if resp else None, r.method, {k: (v[:30] + "...") if k == "cookie" else v for k, v in h.items() if k in ("cookie", "origin", "sec-fetch-site", "sec-fetch-mode")}, "has x-reflex-client-token:", "x-reflex-client-token" in h)
    print([r.method + " " + r.url[:90] for r in reqs if "/assets/" not in r.url])
    print("n requests:", len(reqs), "jar:", [(c["name"], c["secure"], c["sameSite"]) for c in ctx.cookies()])
    b.close()
