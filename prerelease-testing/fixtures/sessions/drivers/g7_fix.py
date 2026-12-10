"""Drive fixapp: upload names (#8181), redirect/download urls (#8183), SharedState links (#8180).

usage: python g7_fix.py <page url> <backend base>
"""

import json
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

URL, BACKEND = sys.argv[1].rstrip("/"), sys.argv[2].rstrip("/")
ORDER = ["direct_js", "r_js", "r_js_external", "r_vb", "r_data", "r_mailto", "d_js", "d_eval", "d_upload", "d_upload_q",
         "d_upload_self", "d_upload_classvar", "fe_dl_var", "d_upload_lower", "d_data", "r_other"]


def wait_text(pg, sel, want, timeout=10):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = pg.inner_text(sel, timeout=500)
            if last == want:
                return last
        except Exception:
            pass
        time.sleep(0.2)
    return last


def bump(how, token="qa-room"):
    try:
        with urllib.request.urlopen(f"{BACKEND}/api/room_bump?how={how}&token={token}", timeout=10) as r:
            return json.loads(r.read())
    except Exception as e:  # noqa: BLE001
        return f"request failed: {e}"


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--no-proxy-server"])
    ctx = b.new_context(accept_downloads=True)
    pg = ctx.new_page()
    ev = []
    pg.on("dialog", lambda d: (ev.append(f"DIALOG {d.message!r}"), d.dismiss()))
    pg.on("download", lambda d: ev.append(f"DOWNLOAD {d.suggested_filename!r} {d.url[:90]}"))
    pg.on("popup", lambda q: (ev.append(f"POPUP {q.url[:90]}"), q.close()))
    pg.on("console", lambda m: ev.append(f"CONSOLE[{m.type}] {m.text[:200]}") if m.type in ("error", "warning") else None)
    pg.on("framenavigated", lambda f: ev.append(f"NAV {f.url[:90]}") if f == pg.main_frame else None)
    pg.goto(URL + "/")
    pg.wait_for_selector("#send")
    pg.wait_for_timeout(2500)

    files = [("hello.txt", b"hello"), ("CON.txt", b"con"), ("a:b.txt", b"ab"), ("C:evil.txt", b"drive"),
             ("NUL", b"nul"), ("ctl\x01x.txt", b"ctl")]
    try:
        pg.set_input_files("#up1 input[type=file]", [{"name": n, "mimeType": "text/plain", "buffer": d} for n, d in files])
    except Exception as e:  # control characters may be refused by the browser API
        print("set_input_files with control char failed:", str(e).splitlines()[0])
        pg.set_input_files("#up1 input[type=file]", [{"name": n, "mimeType": "text/plain", "buffer": d} for n, d in files[:-1]])
    pg.click("#send")
    pg.wait_for_timeout(2500)
    print("upload names seen by the handler:", [t.inner_text() for t in pg.query_selector_all(".uname")])
    print("upload stored as:", [t.inner_text() for t in pg.query_selector_all(".ustored")])

    for bid in ORDER:
        ev.clear()
        pg.click(f"#{bid}")
        pg.wait_for_timeout(1500)
        print(f"{bid}: url={pg.url[len(URL):] or '/'} events={[e for e in ev if 'favicon' not in e]}")
        if not pg.url.rstrip("/").endswith(URL.split("//")[1]) and not pg.url.startswith(URL + "/?"):
            pg.goto(URL + "/")
            pg.wait_for_selector("#send")
            pg.wait_for_timeout(2000)

    # SharedState: two contexts link to the same room
    a, c = pg, b.new_context().new_page()
    c.goto(URL + "/")
    c.wait_for_selector("#rlink")
    c.wait_for_timeout(2000)
    for q in (a, c):
        q.click("#rlink")
    a.wait_for_timeout(800)
    a.click("#rbump")
    print("room after A bumps (A, B):", wait_text(a, "#room", "1"), wait_text(c, "#room", "1"))
    print("server bump how=new:", bump("new"), "-> (A, B):", wait_text(a, "#room", "101"), wait_text(c, "#room", "101"))
    r = bump("old")
    a.wait_for_timeout(2000)
    print("server bump how=old (BaseStateToken):", r, "-> (A, B):", a.inner_text("#room"), c.inner_text("#room"))
    d = b.new_context().new_page()
    d.on("console", lambda m: print("  D console:", m.text[:200]) if m.type == "error" else None)
    d.goto(URL + "/")
    d.wait_for_selector("#rlink_us")
    d.wait_for_timeout(2000)
    d.click("#rlink_us")
    d.wait_for_timeout(800)
    d.click("#rbump")
    print("underscore link token, room after bump:", wait_text(d, "#room", "1"))
    print("server bump of underscore room how=new:", bump("new", "qa_room_2"), "->", wait_text(d, "#room", "101"))
    b.close()
