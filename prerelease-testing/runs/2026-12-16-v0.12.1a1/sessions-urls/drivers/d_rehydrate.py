"""State expiry with a tab left open on /other (not the index page): delete the client's state keys in Redis, then make
(A) an upload, or (B) a normal click, the first event; report which on_load handlers ran and what the handlers saw.
usage: d_rehydrate.py <base url> <hello.txt> <redis port>"""
import re
import subprocess
import sys

from playwright.sync_api import sync_playwright

URL, FILE, RPORT = sys.argv[1:4]


def rcli(*a):
    return subprocess.run(["redis-cli", "-p", RPORT, *a], capture_output=True, text=True).stdout.strip()


def wait_text(pg, sel, pat, timeout=15000):
    waited, last = 0, None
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


def snap(pg):
    return f"count={pg.inner_text('#ocount')} loads(index,other)=({pg.inner_text('#li')},{pg.inner_text('#lo')}) bu={pg.inner_text('#bu')!r} uploaded={pg.inner_text('#uploaded')!r} log={pg.inner_text('#log').splitlines()}"


with sync_playwright() as p:
    br = p.chromium.launch()
    for first in ("upload", "click"):
        ctx = br.new_context()
        pg = ctx.new_page()
        console, up = [], []
        pg.on("console", lambda m: console.append(f"[{m.type}] {m.text}"[:300]) if not re.search(r"Hey developer|\[vite\]|DevTools|favicon", m.text) else None)
        pg.on("response", lambda r: up.append(f"{r.status} {r.text()[:700]}") if "/_upload" in r.url and r.request.method == "POST" else None)
        pg.goto(URL.rstrip("/") + "/other/")
        wait_text(pg, "#lo", r"[1-9]\d*")
        pg.click("#oinc")
        wait_text(pg, "#ocount", "1")
        tok = [v for k, v in pg.evaluate("Object.entries(sessionStorage)") if k.endswith(":token")][0]
        print(f"== first event after expiry: {first}\n  before: {snap(pg)}")
        keys = [k for k in rcli("--scan").splitlines() if tok.split(".")[0] in k or tok in k]
        state_keys = [k for k in keys if "sock" not in k.lower() and "token_manager" not in k.lower()]
        print("  redis keys for this token:", [k.replace(tok, "<tok>")[:70] for k in keys], "-> deleting", len(state_keys))
        for k in state_keys:
            rcli("del", k)
        if first == "upload":
            pg.set_input_files("#up2 input[type=file]", FILE)
            pg.wait_for_timeout(300)
            pg.click("#osend")
            pg.wait_for_timeout(2500)
            print(f"  after upload: {snap(pg)}\n    upload response: {up}")
            pg.click("#oinc")
            pg.wait_for_timeout(1500)
            print(f"  after next click: {snap(pg)}")
        else:
            pg.click("#oinc")
            pg.wait_for_timeout(1500)
            print(f"  after click: {snap(pg)}")
            pg.set_input_files("#up2 input[type=file]", FILE)
            pg.wait_for_timeout(300)
            pg.click("#osend")
            pg.wait_for_timeout(2500)
            print(f"  after upload: {snap(pg)}")
        pg.click("#oinc")
        pg.wait_for_timeout(1000)
        print(f"  after one more click: {snap(pg)}\n  console: {console}")
        ctx.close()
    br.close()
