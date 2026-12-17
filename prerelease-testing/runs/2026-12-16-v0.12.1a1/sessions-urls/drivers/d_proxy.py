"""One deployment shape in Chromium: session exchange, cookies, state across reload / nav / back, upload, the reported
backend url, handler-returned downloads / redirects, a prerendered page without its trailing slash, a second context.
usage: d_proxy.py <page url> <hello.txt> [--map host=ip]... [--no-slash-check]"""
import json
import re
import sys

from playwright.sync_api import sync_playwright

URL, FILE = sys.argv[1:3]
MAPS = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--map"]
BENIGN = re.compile(r"Hey developer|\[vite\]|DevTools|favicon")


def wait_text(pg, sel, pat, timeout=20000):
    waited = 0
    last = None
    while waited < timeout:
        try:
            last = pg.inner_text(sel, timeout=1000)
            if re.fullmatch(pat, last, re.S):
                return last
        except Exception as e:  # noqa: BLE001
            last = f"ERR {type(e).__name__}"
        pg.wait_for_timeout(200)
        waited += 200
    return last


with sync_playwright() as p:
    args = ["--ignore-certificate-errors"]
    if MAPS:
        args.append("--host-resolver-rules=" + ",".join(f"MAP {m.split('=')[0]} {m.split('=')[1]}" for m in MAPS))
    br = p.chromium.launch(args=args)
    ctx = br.new_context(ignore_https_errors=True, accept_downloads=True)
    pg = ctx.new_page()
    console, bad, sess, frames, dls, up = [], [], [], [], [], []
    pg.on("console", lambda m: console.append(f"[{m.type}] {m.text}"[:300]) if not BENIGN.search(m.text) else None)
    pg.on("pageerror", lambda e: console.append(f"[pageerror] {e}"[:300]))
    pg.on("response", lambda r: bad.append(f"{r.status} {r.request.method} {r.url}") if r.status >= 400 and "favicon" not in r.url else None)
    pg.on("response", lambda r: sess.append(f"{r.request.method} {r.status}") if "/_reflex/session" in r.url else None)
    pg.on("response", lambda r: up.append(f"{r.status} {r.url} hdr={r.request.all_headers().get('reflex-backend-url')}") if "_upload" in r.url and r.request.method == "POST" else None)
    pg.on("requestfailed", lambda r: bad.append(f"FAILED {r.method} {r.url} {r.failure}"))
    pg.on("websocket", lambda ws: (frames.append("WS " + ws.url.split("?")[0]), ws.on("framereceived", lambda f: frames.extend(m.group(1) + " " + m.group(2)[:200] for m in re.finditer(r'\{"name":\s*"(_download|_redirect)".*?"payload":\s*(\{.*?\})', f)) if isinstance(f, str) else None)))
    pg.on("download", lambda d: dls.append((d.url, (open(d.path(), "rb").read()[:20].decode("latin1") if not d.failure() else d.failure()))))
    pg.goto(URL)
    print("hydrated:", wait_text(pg, "#li", r"[1-9]\d*"), "| final url:", pg.evaluate("location.href"))
    for _ in range(3):
        pg.click("#inc")
        pg.wait_for_timeout(200)
    print("count:", wait_text(pg, "#count", "3", 8000))
    print("session exchange:", sess)
    print("jar:", [(c["name"][:22], c["domain"], c["secure"], c["sameSite"], c.get("partitionKey")) for c in ctx.cookies()])
    print("bu rendered:", pg.inner_text("#bu"))
    pg.click("#see")
    print("handler:", wait_text(pg, "#seen", r"see\|.*", 5000))
    pg.set_input_files("#up1 input[type=file]", FILE)
    pg.wait_for_timeout(300)
    pg.click("#send")
    print("upload:", repr(wait_text(pg, "#uploaded", r"hello.txt:6", 6000)), up, "| handler:", pg.inner_text("#seen"))
    for btn in ("dl_upload", "dl_bg", "send_dl", "send_stream", "dl_plain", "fe_dl_upload"):
        del frames[:], dls[:]
        if btn.startswith("send"):
            pg.set_input_files("#up1 input[type=file]", FILE)
            pg.wait_for_timeout(300)
        pg.click("#" + btn)
        pg.wait_for_timeout(2000)
        print(f"{btn}: event={[f for f in frames if not f.startswith('WS')]} download={dls}")
    pg.reload()
    print("after reload:", wait_text(pg, "#count", "3", 10000), "sockets:", [f for f in frames if f.startswith("WS")])
    pg.click("#tolink")
    print("after nav /other:", wait_text(pg, "#ocount", "3", 10000), pg.evaluate("location.href"))
    pg.go_back()
    print("after back:", wait_text(pg, "#count", "3", 10000))
    if "--no-slash-check" not in sys.argv:
        resp = pg.goto(URL.rstrip("/") + "/other")
        chain = []
        r = resp.request
        while r:
            chain.append(r.url)
            r = r.redirected_from
        print("goto /other (no slash): final", pg.evaluate("location.href"), "status", resp.status, "chain", chain[::-1], "count:", wait_text(pg, "#ocount", "3", 10000))
        del frames[:], dls[:]
        pg.click("#rd_upload_ext") if pg.query_selector("#rd_upload_ext") else None
        pg.goto(URL)
        wait_text(pg, "#count", "3", 10000)
    del frames[:], dls[:]
    pg.click("#rd_upload_ext")
    pg.wait_for_timeout(2000)
    print(f"rd_upload_ext: event={[f for f in frames if not f.startswith('WS')]} download={dls} url={pg.evaluate('location.href')}")
    ctx2 = br.new_context(ignore_https_errors=True)
    p2 = ctx2.new_page()
    p2.goto(URL)
    print("second context count:", wait_text(p2, "#count", "0", 10000), "bu:", p2.inner_text("#bu"))
    print("bad responses:", bad)
    print("console:", console)
    br.close()
