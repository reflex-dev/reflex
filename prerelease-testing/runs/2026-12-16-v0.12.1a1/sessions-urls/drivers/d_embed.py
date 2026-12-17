"""#8265: the upload-403 toast, top level and embedded over plain HTTP.
usage: d_embed.py <app url (non-loopback http)> <host page url with ?src=> <loopback app url> <loopback host page url> <hello.txt>"""
import re
import sys

from playwright.sync_api import sync_playwright

APP, HOST, LOOP, LOOPHOST, FILE = sys.argv[1:6]


def toasts(fr):
    return fr.evaluate("[...document.querySelectorAll('[data-sonner-toast]')].map(e => e.innerText)")


def run(br, label, url, frame_url=None, clear=False):
    ctx = br.new_context()
    pg = ctx.new_page()
    console, st = [], []
    pg.on("console", lambda m: console.append(f"[{m.type}] {m.text}"[:330]) if not re.search(r"Hey developer|\[vite\]|DevTools|favicon", m.text) else None)
    pg.on("response", lambda r: st.append(r.status) if "/_upload" in r.url and r.request.method == "POST" else None)
    pg.goto(url)
    pg.wait_for_timeout(3500)
    fr = pg if frame_url is None else next(f for f in pg.frames if f.url.startswith(frame_url))
    fr.click("#inc")
    pg.wait_for_timeout(600)
    if clear:
        ctx.clear_cookies()
    fr.set_input_files("#up1 input[type=file]", FILE)
    pg.wait_for_timeout(300)
    fr.click("#send")
    pg.wait_for_timeout(2500)
    print(f"[{label}] count={fr.inner_text('#count')} upload_status={st} uploaded={fr.inner_text('#uploaded')!r}\n    toast={toasts(fr)}\n    cookies={[(c['name'][:14], c['domain']) for c in ctx.cookies()]}\n    console={console}")
    if st and st[-1] == 403:
        # follow the advice: reload, then try again
        (pg.reload() if frame_url is None else fr.evaluate("location.reload()"))
        pg.wait_for_timeout(3500)
        fr = pg if frame_url is None else next(f for f in pg.frames if f.url.startswith(frame_url))
        del st[:]
        fr.set_input_files("#up1 input[type=file]", FILE)
        pg.wait_for_timeout(300)
        fr.click("#send")
        pg.wait_for_timeout(2500)
        print(f"    after reload: count={fr.inner_text('#count')} upload_status={st} toast={toasts(fr)}")
    pg.screenshot(path=f"{sys.argv[6]}/embed_{label}.png") if len(sys.argv) > 6 else None
    ctx.close()


with sync_playwright() as p:
    br = p.chromium.launch()
    run(br, "top_level_cookies_cleared", APP, clear=True)
    run(br, "embedded_cross_site_http_nonloopback", HOST + "?src=" + APP, frame_url=APP)
    run(br, "embedded_cross_site_loopback", LOOPHOST + "?src=" + LOOP, frame_url=LOOP)
    run(br, "top_level_normal", APP)
    br.close()
