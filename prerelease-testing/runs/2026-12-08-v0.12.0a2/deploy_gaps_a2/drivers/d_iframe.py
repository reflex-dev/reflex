"""Cross-site iframe: parent http://localhost:3461/ embeds the app at http://127.0.0.1:3460/.
usage: python d_iframe.py <parent_url> [--3pc-phaseout] [--block-3pc-pref] [--tag X]
inc x3 inside the frame, reload the top page twice and the frame once; report count/token, cookies (partitionKey), console."""
import json
import os
import shutil
import sys
import tempfile
import time

from playwright.sync_api import sync_playwright

URL = sys.argv[1]
args = []
if "--3pc-phaseout" in sys.argv:
    args.append("--test-third-party-cookie-phaseout")
prefs_block = "--block-3pc-pref" in sys.argv
TAG = sys.argv[sys.argv.index("--tag") + 1] if "--tag" in sys.argv else "iframe"
console, reqs = [], []


def frame_text(pg, sel, want=None, timeout=15):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = pg.frame_locator("#app").locator(sel).inner_text(timeout=1000).strip()
            if want is None or last == str(want):
                return last
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.25)
    return last


def frame_token(pg):
    fr = pg.frames[1] if len(pg.frames) > 1 else None
    if not fr:
        return None
    try:
        ss = fr.evaluate("() => Object.fromEntries(Object.entries(sessionStorage))")
    except Exception as e:  # noqa: BLE001
        return f"ERR {str(e).splitlines()[0][:120]}"
    return next((v for k, v in ss.items() if k.endswith(":token")), None)


with sync_playwright() as p:
    udd = tempfile.mkdtemp(prefix="pw-iframe-")
    if prefs_block:
        os.makedirs(os.path.join(udd, "Default"), exist_ok=True)
        json.dump({"profile": {"block_third_party_cookies": True, "cookie_controls_mode": 1}},
                  open(os.path.join(udd, "Default", "Preferences"), "w"))
    ctx = p.chromium.launch_persistent_context(udd, executable_path="/opt/pw-browsers/chromium", args=args, headless=True)
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    pg.on("console", lambda m: console.append(f"[{m.type}] {m.text[:220]}"))
    pg.on("response", lambda r: reqs.append((r.request.method, r.url.split('?')[0], r.status)) if ("/_reflex" in r.url or "/_upload" in r.url) else None)
    cdp = ctx.new_cdp_session(pg)
    cdp.send("Network.enable")
    blocked = []
    cdp.on("Network.responseReceivedExtraInfo", lambda e: blocked.extend(
        [f"{c['cookie']['name'] if 'cookie' in c else c.get('cookieLine','')[:30]}:{c.get('blockedReasons')}" for c in e.get("blockedCookies", [])]))
    pg.goto(URL)
    c0 = frame_text(pg, "#count", "0", 20)
    time.sleep(1.5)
    tok0 = frame_token(pg)
    for i in range(3):
        try:
            pg.frame_locator("#app").locator("#inc").click(timeout=5000)
        except Exception as e:  # noqa: BLE001
            res_err = str(e).splitlines()[0][:120]
        frame_text(pg, "#count", str(i + 1), 8)
    res = {"frame_token0": tok0, "tag": TAG, "args": args, "pref_block_3pc": prefs_block, "initial": c0, "after_inc": frame_text(pg, "#count")}
    for i in range(2):
        pg.reload()
        res[f"top_reload{i}"] = frame_text(pg, "#count", "3", 12)
        res[f"top_reload{i}_token_same"] = frame_token(pg) == tok0
    try:
        pg.frames[1].evaluate("location.reload()")
    except Exception as e:  # noqa: BLE001
        res["frame_reload_err"] = str(e)[:100]
    time.sleep(0.5)
    res["frame_reload"] = frame_text(pg, "#count", "3", 12)
    try:
        res["frame_body_text"] = pg.frames[1].inner_text("body", timeout=3000)[:300]
    except Exception as e:  # noqa: BLE001
        res["frame_body_text"] = f"ERR {e}"[:200]
    pg.screenshot(path=f"/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2/apps/deploy_gaps_a2/out/iframe-{TAG.replace(' ', '_')}.png")
    res["cookies"] = [(c["name"][:22], c["domain"], c["secure"], c.get("sameSite"), c.get("partitionKey")) for c in ctx.cookies()]
    res["session_requests"] = reqs[:8]
    res["blocked_cookies"] = sorted(set(blocked))[:6]
    res["console"] = [m for m in console if "Hey developer" not in m][:8]
    print(json.dumps(res, indent=1))
    ctx.close()
    shutil.rmtree(udd, ignore_errors=True)
