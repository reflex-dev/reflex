"""Keep tabs open across rolling restarts: the main tab clicks `inc` every INTERVAL s until <ctrl>/stop exists.

usage: python d_roll.py <url> <ctrl_dir> [--interval 1.0] [--ignore-cert]
Protocol: writes <ctrl>/ready after setup. A second browser context ("idle") opens at the start, clicks twice, then only
sits there. Whenever <ctrl>/reload<i> appears: the main tab waits until its count settles at the expected value (<=15 s),
records it, reloads, records count/token (state kept?), then the idle context reloads too; writes <ctrl>/res<i> (json).
The main tab samples count/token after every click; a token change is recorded as a reset.
At <ctrl>/stop: settle, write <ctrl>/summary.json (clicks, final count, lost clicks, resets, session POST statuses, socket opens,
console lines, non-2xx) and exit.
"""
import collections
import json
import os
import sys
import time

from playwright.sync_api import sync_playwright

from qa import Rec, token_of, wait_text

URL, CTRL = sys.argv[1], sys.argv[2]
IV = float(sys.argv[sys.argv.index("--interval") + 1]) if "--interval" in sys.argv else 1.0
IGN = "--ignore-cert" in sys.argv
os.makedirs(CTRL, exist_ok=True)
T0 = time.time()


def now():
    return round(time.time() - T0, 1)


def num(s):
    try:
        return int(s)
    except Exception:  # noqa: BLE001
        return None


def settle(pg, want, timeout=15):
    return wait_text(pg, "#count", str(want), timeout)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--ignore-certificate-errors"] if IGN else [])
    ctx = b.new_context(ignore_https_errors=IGN)
    rec = Rec(ctx, "main")
    pg = ctx.new_page()
    pg.goto(URL)
    wait_text(pg, "#count", "0", 20)
    time.sleep(2)
    ictx = b.new_context(ignore_https_errors=IGN)
    irec = Rec(ictx, "idle")
    ipg = ictx.new_page()
    ipg.goto(URL)
    wait_text(ipg, "#count", "0", 20)
    time.sleep(1)
    ipg.click("#inc"); ipg.click("#inc")
    idle_expect = num(wait_text(ipg, "#count", "2", 8))
    idle_tok = token_of(ipg)
    tok = token_of(pg)
    clicks = 0      # clicks since the last reset
    total_clicks = 0
    resets, mismatches, results = [], [], []
    itrace = [(now(), "start", idle_tok, idle_expect)]  # VERIFIER: idle context sampled every loop
    open(f"{CTRL}/ready", "w").write("1")
    i = 1
    while not os.path.exists(f"{CTRL}/stop"):
        if os.path.exists(f"{CTRL}/reload{i}"):
            pre = settle(pg, clicks)
            if num(pre) != clicks:
                mismatches.append({"t": now(), "at": f"before reload{i}", "expected": clicks, "shown": pre})
            pg.reload()
            got = settle(pg, clicks, 15)
            t2 = token_of(pg)
            ipg.reload()
            igot = wait_text(ipg, "#count", str(idle_expect), 15)
            r = {"round": i, "t": now(), "expected": clicks, "before_reload": pre, "after_reload": got, "token_same": t2 == tok,
                 "idle_expected": idle_expect, "idle_after_reload": igot, "idle_token_same": token_of(ipg) == idle_tok,
                 "cookies": sorted(c["name"] for c in ctx.cookies())}
            if t2 != tok or num(got) != clicks:
                resets.append({"t": now(), "at": f"reload{i}", "expected": clicks, "shown": got, "token_same": t2 == tok})
                tok, clicks = t2, num(got) or 0
            if token_of(ipg) != idle_tok or num(igot) != idle_expect:
                idle_tok, idle_expect = token_of(ipg), num(igot)
            results.append(r)
            open(f"{CTRL}/res{i}", "w").write(json.dumps(r))
            print(json.dumps(r), flush=True)
            i += 1
            continue
        try:
            pg.click("#inc", timeout=3000)
            clicks += 1
            total_clicks += 1
        except Exception as e:  # noqa: BLE001
            mismatches.append({"t": now(), "click_error": str(e)[:120]})
        time.sleep(IV)
        try:  # VERIFIER: sample the idle context's token and count
            it, ic = token_of(ipg), ipg.inner_text("#count", timeout=1000).strip()
            if (it, ic) != itrace[-1][2:]:
                itrace.append((now(), "live", it, ic))
        except Exception as e:  # noqa: BLE001
            itrace.append((now(), "err", str(e)[:80], None))
        t = token_of(pg)
        if t != tok:
            shown = pg.inner_text("#count").strip()
            resets.append({"t": now(), "at": "live", "expected": clicks, "shown": shown})
            tok, clicks = t, num(shown) or 0
    final = settle(pg, clicks, 20)
    posts = [r["status"] for r in rec.requests if "/_reflex/session" in r["url"]]
    summary = {
        "seconds": now(), "total_clicks": total_clicks, "clicks_since_last_reset": clicks, "final_count": final,
        "lost_clicks": clicks - (num(final) or 0), "resets": resets, "mismatches": mismatches, "reload_results": results,
        "session_posts": dict(collections.Counter(posts)), "ws_opened_main": len(rec.ws), "ws_opened_idle": len(irec.ws),
        "idle_session_posts": dict(collections.Counter(r["status"] for r in irec.requests if "/_reflex/session" in r["url"])),
        "non2xx": [(r["method"], r["url"].split("/", 3)[-1], r["status"]) for r in rec.requests + irec.requests if r["status"] >= 400][:20],
        "console_main": dict(collections.Counter(m[:200] for m in rec.console if "Hey developer" not in m)),
        "console_idle": dict(collections.Counter(m[:200] for m in irec.console if "Hey developer" not in m)),
    }
    summary["idle_trace"] = itrace
    def sess(rr):
        return [{k: (r.get(k) if k != "req_headers" else {h: v for h, v in (r.get(k) or {}).items() if h in ("cookie", "reflex-client-token")}) for k in ("url", "status", "req_headers", "req_body", "resp_body")} for r in rr.requests if "/_reflex/session" in r["url"]]
    open(f"{CTRL}/dump.json", "w").write(json.dumps({"main_sess": sess(rec), "idle_sess": sess(irec),
        "main_ws": [{"url": w["url"], "sent": w["sent"][:6], "recv": [f[:300] for f in w["recv"][:6]]} for w in rec.ws],
        "idle_ws": [{"url": w["url"], "sent": w["sent"][:6], "recv": [f[:300] for f in w["recv"][:6]]} for w in irec.ws]}, indent=1, default=str))
    open(f"{CTRL}/summary.json", "w").write(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1), flush=True)
    b.close()
