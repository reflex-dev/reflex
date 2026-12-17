"""Time-to-populate of the rendered router.session.backend_url and time-to-navigate of redirects. usage: d_timing.py <url>"""
import sys, time
from playwright.sync_api import sync_playwright
URL = sys.argv[1]
with sync_playwright() as p:
    br = p.chromium.launch(args=["--ignore-certificate-errors"])
    ctx = br.new_context(ignore_https_errors=True, accept_downloads=True)
    for btn in ["rd_plain", "fe_rd_var", "fe_rd_cond", "rd_upload", "uplink", "rd_selfvar"]:
        pg = ctx.new_page()
        ws = []
        dls = []
        pg.on("websocket", lambda w: ws.append(w.url[:60]))
        pg.on("download", lambda d: dls.append(d.url))
        t0 = time.time()
        pg.goto(URL)
        t_bu = None
        while time.time() - t0 < 10:
            if pg.inner_text("#bu") not in ("", "<n/a>") or (pg.inner_text("#li") != "0" and pg.inner_text("#bu") == "<n/a>"):
                t_bu = time.time() - t0
                break
            pg.wait_for_timeout(50)
        bu = pg.inner_text("#bu")
        li = pg.inner_text("#li")
        t1 = time.time()
        pg.click("#" + btn)
        t_nav = None
        while time.time() - t1 < 8:
            if pg.evaluate('location.href') != URL or dls:
                t_nav = time.time() - t1
                break
            pg.wait_for_timeout(50)
        print(f"{btn:12} bu={bu!r} populated_after={t_bu and round(t_bu, 2)}s on_load_index={li} sockets={len(ws)} -> url={pg.evaluate('location.href')} downloads={dls} after={t_nav and round(t_nav, 2)}s", flush=True)
        pg.close()
    br.close()
