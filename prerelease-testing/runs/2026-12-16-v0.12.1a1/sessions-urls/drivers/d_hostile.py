"""Forge the client-reported backend url. For each hostile value: (A) rewrite backend_url in the socket.io CONNECT packet
of a real Chromium page (route_web_socket), then read router.session.backend_url as rendered (#bu), as a handler sees it
(#seen) and the url the backend puts in a handler-returned rx.download / rx.redirect; (B) with an honest socket, forge
the Reflex-Backend-Url header of an upload whose handler returns rx.download, then check what the next socket event sees.
A second, honest browser context ("victim") stays open the whole time and is re-checked after every value.
usage: d_hostile.py <page url> <hello.txt> [--out f.json]"""
import json
import re
import sys
import time

from playwright.sync_api import sync_playwright

URL, FILE = sys.argv[1:3]
OUT = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
VALUES = {
    "other_origin": "http://evil.example/",
    "other_origin_https_path": "https://evil.example/a/b/",
    "javascript": "javascript:alert(document.domain)//x/",
    "javascript_slash": "javascript://evil.example/%0aalert(1)/",
    "data": "data:text/html,<script>alert(1)</script>/",
    "scheme_relative": "//evil.example/",
    "no_trailing_slash": "http://evil.example",
    "userinfo": "http://localhost:8100@evil.example/",
    "backslash_at": "http://localhost:8100\\@evil.example/",
    "backslash_host": "http://evil.example\\.localhost:8100/",
    "crlf": "http://evil.example/\r\nSet-Cookie: x=1/",
    "pct_crlf": "http://evil.example/%0d%0aSet-Cookie:x=1/",
    "tab": "http://evil.example/\ta/",
    "space": "http://evil.example/a b/",
    "html_no_space": "http://evil.example/\"><svg/onload=alert(1)>/",
    "quote_js": "http://evil.example/'+alert(1)+'/",
    "backtick_tpl": "http://evil.example/`${alert(1)}`/",
    "source_text": "http://evil.example/getBackendURL(env.UPLOAD)/",
    "unicode": "http://évil.example/",
    "idn_puny": "http://xn--vil-dma.example/",
    "long_2048": "http://evil.example/" + "a" * (2048 - 21) + "/",
    "long_2049": "http://evil.example/" + "a" * (2049 - 21) + "/",
    "traversal": "http://localhost:8100/../../../etc/",
    "dotdot_origin": "http://localhost:8100/..//evil.example/",
    "query": "http://evil.example/?x=1/",
    "fragment": "http://evil.example/#/",
    "bad_port": "http://evil.example:99999/",
    "port_text": "http://evil.example:abc/",
    "upper_scheme": "HTTP://EVIL.example/",
    "ws_scheme": "ws://evil.example/",
    "ftp": "ftp://evil.example/",
    "file": "file:///etc/",
    "empty_host": "http:///evil.example/",
    "ipv6": "http://[::1]:8100/",
    "ipv6_bad": "http://[::1/",
    "nul": "http://evil.example/\x00/",
    "empty": "",
    "number": 12345,
    "list": ["http://evil.example/"],
    "dict": {"href": "http://evil.example/"},
    "null": None,
    "bool": True,
}
ONLY = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None


def wait_text(pg, sel, pat, timeout=20):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = pg.inner_text(sel, timeout=1000)
            if re.fullmatch(pat, last, re.S):
                return last
        except Exception as e:  # noqa: BLE001
            last = f"ERR {type(e).__name__}"
        time.sleep(0.2)
    return last


def short(v):
    s = v if isinstance(v, str) else json.dumps(v)
    return s if len(s) < 200 else s[:60] + f"...<{len(s)} chars>..." + s[-20:]


EV = re.compile(r'\{"name":\s*"(_download|_redirect)".*?"payload":\s*(\{.*?\})')
results = {}
with sync_playwright() as p:
    br = p.chromium.launch()
    vctx = br.new_context(accept_downloads=True)
    victim = vctx.new_page()
    vframes = []
    victim.on("websocket", lambda ws: ws.on("framereceived", lambda f: vframes.extend(m.group(0)[:300] for m in EV.finditer(f)) if isinstance(f, str) else None))
    victim.goto(URL)
    wait_text(victim, "#count", r"\d+")
    victim_bu0 = victim.inner_text("#bu")
    print("victim bu:", victim_bu0, flush=True)
    for name, forged in VALUES.items():
        if ONLY and name not in ONLY:
            continue
        res = {"forged": short(forged)}
        # A: forged CONNECT packet
        ctx = br.new_context(accept_downloads=True)
        pg = ctx.new_page()
        pg.set_default_timeout(8000)
        console, frames, downloads, navs, sent = [], [], [], [], []
        pg.on("console", lambda m: console.append(f"[{m.type}] {m.text}"[:300]) if not re.search(r"Hey developer|\[vite\]|DevTools", m.text) else None)
        pg.on("pageerror", lambda e: console.append(f"[pageerror] {e}"[:300]))
        pg.on("download", lambda d: downloads.append(d.url[:300]))
        pg.on("dialog", lambda d: (console.append(f"[DIALOG] {d.message}"), d.dismiss()))
        pg.on("request", lambda r: navs.append(r.url[:200]) if "evil" in r.url or r.is_navigation_request() else None)

        def handler(ws, forged=forged, frames=frames, sent=sent):
            server = ws.connect_to_server()

            def to_server(m):
                if isinstance(m, str) and m.startswith("40") and '"backend_url"' in m:
                    i = m.index("{")
                    d = json.loads(m[i:])
                    sent.append(d.get("backend_url"))
                    d["backend_url"] = forged
                    m = m[:i] + json.dumps(d)
                server.send(m)

            def to_page(m):
                if isinstance(m, str):
                    frames.extend(x.group(1) + " " + x.group(2)[:300] for x in EV.finditer(m))
                ws.send(m)

            ws.on_message(to_server)
            server.on_message(to_page)

        pg.route_web_socket(re.compile(r"_event"), handler)
        try:
            pg.goto(URL)
            res["hydrated"] = wait_text(pg, "#count", r"\d+")
            time.sleep(0.6)
            res["honest_value"] = sent[:1]
            res["A_bu_rendered"] = short(pg.inner_text("#bu"))
            pg.click("#see")
            res["A_bu_handler"] = short((wait_text(pg, "#seen", r"see\|.*", 5) or "").split("|path=")[0])
            pg.click("#dl_upload")
            time.sleep(1.5)
            res["A_url_after_download"] = pg.url[:200]
            if pg.url.rstrip("/") != URL.rstrip("/"):
                pg.goto(URL)
                wait_text(pg, "#count", r"\d+")
                time.sleep(0.6)
            pg.click("#rd_upload_ext", timeout=5000)
            time.sleep(1.5)
            res["A_events"] = [short(f) for f in frames]
            res["A_downloads"] = list(downloads)
            res["A_url_after"] = pg.url[:200]
            res["A_requests"] = list(navs)
            res["A_console"] = list(console)
        except Exception as e:  # noqa: BLE001
            res["A_driver_error"] = f"{type(e).__name__}: {str(e)[:300]}"
        ctx.close()
        # B: forged upload header, honest socket. Only values a header can carry.
        if isinstance(forged, str) and forged and all(32 <= ord(c) < 127 for c in forged):
            ctx = br.new_context(accept_downloads=True)
            pg = ctx.new_page()
            console, frames, upresp = [], [], []
            pg.on("console", lambda m: console.append(f"[{m.type}] {m.text}"[:300]) if not re.search(r"Hey developer|\[vite\]|DevTools", m.text) else None)
            pg.on("websocket", lambda ws: ws.on("framereceived", lambda f: frames.extend(x.group(1) + " " + x.group(2)[:300] for x in EV.finditer(f)) if isinstance(f, str) else None))
            pg.on("response", lambda r: upresp.append(r.status) if "/_upload" in r.url and r.request.method == "POST" else None)
            pg.route(re.compile(r"/_upload/?(\?.*)?$"), (lambda f: (lambda route: route.continue_(headers={**route.request.headers, "reflex-backend-url": f})))(forged))
            try:
                pg.goto(URL)
                wait_text(pg, "#count", r"\d+")
                time.sleep(0.6)
                pg.set_input_files("#up1 input[type=file]", FILE)
                time.sleep(0.3)
                pg.click("#send_dl")
                res["B_bu_upload_handler"] = short((wait_text(pg, "#seen", r"upload_dl\|.*", 6) or "").split("|path=")[0])
                time.sleep(1.0)
                res["B_upload_status"] = list(upresp)
                res["B_bu_rendered_after_upload"] = short(pg.inner_text("#bu"))
                res["B_events"] = [short(f) for f in frames]
                pg.click("#see")
                res["B_bu_next_socket_event"] = short((wait_text(pg, "#seen", r"see\|.*", 5) or "").split("|path=")[0])
                res["B_console"] = list(console)
            except Exception as e:  # noqa: BLE001
                res["B_driver_error"] = f"{type(e).__name__}: {str(e)[:300]}"
            ctx.close()
        # victim re-check
        del vframes[:]
        victim.click("#see")
        vb = (wait_text(victim, "#seen", r"see\|.*", 5) or "").split("|path=")[0]
        victim.click("#dl_upload")
        time.sleep(0.8)
        res["victim"] = "clean" if (victim.inner_text("#bu") == victim_bu0 and vb == "see|bu=" + victim_bu0 and all("evil" not in f for f in vframes) and vframes) else f"CHANGED bu={victim.inner_text('#bu')!r} handler={vb!r} frames={vframes}"
        results[name] = res
        print(name, json.dumps(res), flush=True)
    br.close()
if OUT:
    json.dump(results, open(OUT, "w"), indent=1)
