"""Click every download/redirect/upload button of suapp on one page URL and record, per button: the frontend event the
backend sent (websocket / upload response payload), the download Chromium started (url, filename, bytes), the page url
afterwards, console and 4xx/5xx.
usage: d_urls.py <page url> <hello.txt> [--ignore-cert] [--only a,b] [--map host=ip] [--out file.json]"""
import json
import re
import sys
import time

from playwright.sync_api import sync_playwright

URL, FILE = sys.argv[1:3]
IGN = "--ignore-cert" in sys.argv
ONLY = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
MAPS = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--map"]
OUT = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None

BUTTONS = [
    "dl_upload", "dl_upload_fstr", "dl_upload_plus", "dl_upload_selfvar", "dl_upload_space", "dl_upload_classvar",
    "dl_plain", "dl_abs", "dl_data", "dl_yield2", "dl_bg", "dl_chain",
    "rd_upload", "rd_upload_ext", "rd_plain", "rd_replace", "rd_selfvar", "rd_classvar", "rd_plain_upload",
    "cs_upload", "clip_upload", "toast_upload",
    "fe_dl_upload", "fe_dl_statevar", "fe_dl_plain", "fe_dl_data", "fe_rd_var", "fe_rd_fstr", "fe_rd_cond", "fe_rd_upload",
    "uplink", "send", "send_dl", "send_rd", "send_stream",
]
BENIGN = re.compile(r"Hey developer|\[vite\]|DevTools|favicon")


def wait_text(pg, sel, pat, timeout=25):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = pg.inner_text(sel, timeout=1000)
            if re.fullmatch(pat, last):
                return last
        except Exception as e:  # noqa: BLE001
            last = f"ERR {type(e).__name__}"
        time.sleep(0.2)
    return last


results = {}
with sync_playwright() as p:
    args = []
    if IGN:
        args.append("--ignore-certificate-errors")
    if MAPS:
        args.append("--host-resolver-rules=" + ",".join(f"MAP {m.split('=')[0]} {m.split('=')[1]}" for m in MAPS))
    br = p.chromium.launch(args=args)
    ctx = br.new_context(ignore_https_errors=IGN, accept_downloads=True)
    ctx.grant_permissions(["clipboard-read", "clipboard-write"])
    for name in BUTTONS:
        if ONLY and name not in ONLY:
            continue
        pg = ctx.new_page()
        console, bad, frames, downloads, upresp = [], [], [], [], []
        pg.on("console", lambda m: console.append(f"[{m.type}] {m.text}"[:400]) if not BENIGN.search(m.text) else None)
        pg.on("pageerror", lambda e: console.append(f"[pageerror] {e}"[:400]))
        pg.on("response", lambda r: bad.append(f"{r.status} {r.request.method} {r.url}") if r.status >= 400 and "favicon" not in r.url else None)

        def on_ws(ws):
            def rec(f):
                if isinstance(f, str) and ("_download" in f or "_redirect" in f or "_call_script" in f or "_set_clipboard" in f or "_call_function" in f):
                    for m in re.finditer(r'\{"name":\s*"(_download|_redirect|_call_script|_set_clipboard|_call_function)".*?"payload":\s*(\{.*?\})', f):
                        frames.append(m.group(1) + " " + m.group(2)[:400])
            ws.on("framereceived", rec)

        pg.on("websocket", on_ws)

        def on_resp(r):
            if "/_upload" in r.url and r.request.method == "POST":
                try:
                    upresp.append(f"{r.status} hdr={r.request.all_headers().get('reflex-backend-url')} body={r.text()[:600]}")
                except Exception as e:  # noqa: BLE001
                    upresp.append(f"{r.status} ERR {e}")

        pg.on("response", on_resp)

        def on_dl(d):
            rec = {"url": d.url, "filename": d.suggested_filename}
            try:
                path = d.path()
                rec["bytes"] = open(path, "rb").read()[:40].decode("latin1") if path else None
            except Exception as e:  # noqa: BLE001
                rec["failure"] = str(e)[:200]
            downloads.append(rec)

        pg.on("download", on_dl)
        res = {}
        try:
            pg.goto(URL)
            res["hydrated"] = wait_text(pg, "#count", r"\d+")
            pg.wait_for_timeout(800)
            res["bu"] = pg.inner_text("#bu")
            if name.startswith("send"):
                pg.set_input_files("#up1 input[type=file]", FILE)
                pg.wait_for_timeout(400)
            pg.click("#" + name)
            pg.wait_for_timeout(2500)
            res["url_after"] = pg.evaluate("location.href")
            try:
                res["cs"] = pg.inner_text("#cs", timeout=500)
                res["uploaded"] = pg.inner_text("#uploaded", timeout=500)
                res["seen"] = pg.inner_text("#seen", timeout=500)
            except Exception:  # noqa: BLE001
                res["body"] = pg.inner_text("body", timeout=1000)[:120]
            if name == "clip_upload":
                res["clipboard"] = pg.evaluate("navigator.clipboard.readText()")
            if name == "toast_upload":
                res["toast"] = pg.evaluate("[...document.querySelectorAll('[data-sonner-toast]')].map(e => e.innerText)")
        except Exception as e:  # noqa: BLE001
            res["driver_error"] = f"{type(e).__name__}: {str(e)[:300]}"
        res.update(event=frames, downloads=downloads, upload_resp=upresp, console=console, bad=bad)
        results[name] = res
        print(name, json.dumps(res), flush=True)
        pg.close()
    ctx.close()
    br.close()
if OUT:
    json.dump(results, open(OUT, "w"), indent=1)
