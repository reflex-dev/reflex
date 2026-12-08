"""EmbedPlugin driver (upgrade_paths_a2): host page on another origin mounts the app; inc, host reloads, upload, nav.

usage: python emb_drive.py <host_url> <out.json> <shot.png> [--ignore-cert] [--block-3pc] [--3pc-phaseout]
--block-3pc: persistent profile with the "block third-party cookies" preference; --3pc-phaseout: Chromium's phase-out test flag.
Prints one JSON summary line: mounted, counts after inc / reload1 / reload2, token stability, upload, nav, cookies,
session POST statuses, websocket opens, console errors/warnings, failed requests.
"""

import json
import os
import sys
import tempfile
import time

from qa import Rec, sync_playwright

HOST, OUT, SHOT = sys.argv[1], sys.argv[2], sys.argv[3]
IGN = "--ignore-cert" in sys.argv
UPFILE = "/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2/apps/upgrade_paths_a2/run/up.txt"
open(UPFILE, "w").write("z" * 777)


def txt(pg, sel):
    try:
        return pg.inner_text(sel, timeout=800).strip()
    except Exception as e:  # noqa: BLE001
        return f"<{type(e).__name__}>"


def wait_sel(pg, sel, timeout=40):
    end = time.time() + timeout
    while time.time() < end:
        t = txt(pg, sel)
        if not t.startswith("<"):
            return t
        time.sleep(0.3)
    return None


def tok(pg):
    try:
        ss = pg.evaluate("() => Object.fromEntries(Object.entries(sessionStorage))")
    except Exception:  # noqa: BLE001
        return None
    return {k: v[:10] for k, v in ss.items() if "token" in k}


R = {"host": HOST}
with sync_playwright() as p:
    args = ["--ignore-certificate-errors"] if IGN else []
    if "--3pc-phaseout" in sys.argv:
        args.append("--test-third-party-cookie-phaseout")
    R["browser"] = {"args": args, "block_3pc_pref": "--block-3pc" in sys.argv}
    if "--block-3pc" in sys.argv:
        udd = tempfile.mkdtemp(prefix="qa-emb-")
        os.makedirs(os.path.join(udd, "Default"))
        json.dump({"profile": {"block_third_party_cookies": True, "cookie_controls_mode": 1}}, open(os.path.join(udd, "Default", "Preferences"), "w"))
        b = ctx = p.chromium.launch_persistent_context(udd, executable_path="/opt/pw-browsers/chromium", args=args, headless=True, ignore_https_errors=IGN)
    else:
        b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=args)
        ctx = b.new_context(ignore_https_errors=IGN)
    rec = Rec(ctx, "E")
    pg = ctx.new_page()
    pg.goto(HOST)
    R["mounted"] = wait_sel(pg, "#reflex-root #count") is not None
    R["host_title_kept"] = txt(pg, "#host-title")
    time.sleep(3)
    R["tok0"] = txt(pg, "#tok")[:10]
    R["ss0"] = tok(pg)
    for _ in range(3):
        try:
            pg.click("#inc", timeout=3000)
        except Exception as e:  # noqa: BLE001
            R.setdefault("click_err", str(e)[:200])
        time.sleep(0.4)
    time.sleep(1.5)
    R["count_after_inc3"] = txt(pg, "#count")
    for i in (1, 2):
        pg.reload()
        wait_sel(pg, "#reflex-root #count")
        time.sleep(4)
        R[f"count_after_reload{i}"] = txt(pg, "#count")
        R[f"tok_after_reload{i}"] = txt(pg, "#tok")[:10]
    try:
        pg.set_input_files("#up1 input[type=file]", UPFILE)
        time.sleep(0.3)
        pg.click("#send")
        time.sleep(3)
    except Exception as e:  # noqa: BLE001
        R["upload_err"] = str(e)[:200]
    R["uploaded"] = txt(pg, "#uploaded")
    try:
        pg.click("#tolink", timeout=3000)
        R["nav_other"] = wait_sel(pg, "#ocount", 10)
        R["host_url_after_nav"] = pg.url
        pg.click("#home", timeout=3000)
        R["nav_home"] = wait_sel(pg, "#count", 10)
    except Exception as e:  # noqa: BLE001
        R["nav_err"] = str(e)[:200]
    pg.screenshot(path=SHOT, full_page=True)
    R["ss_end"] = tok(pg)
    R["cookies"] = [f"{c['name']} dom={c['domain']} secure={c['secure']} ss={c['sameSite']} part={c.get('partitionKey')}" for c in ctx.cookies()]
    R["session_posts"] = [x["status"] for x in rec.requests if "/_reflex/session" in x["url"]]
    R["uploads"] = [x["status"] for x in rec.requests if "/_upload" in x["url"]]
    R["ws"] = [w["url"].split("?")[0] for w in rec.ws]
    R["ws_frames_recv"] = sum(len(w["recv"]) for w in rec.ws)
    R["bad_requests"] = [f"{x['method']} {x['url']} {x['status']}" for x in rec.requests if x["status"] >= 400]
    R["console"] = sorted({c[:300] for c in rec.console if not c.startswith("[log] Disconnect") and "[debug]" not in c})
    R["failed"] = rec.failed[:8]
    b.close()
with open(OUT, "w") as f:
    json.dump(R, f, indent=1)
print(json.dumps(R))
