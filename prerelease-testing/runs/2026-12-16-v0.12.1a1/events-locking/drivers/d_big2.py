"""#8234 with a custom REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE and/or the polling transport.

BASE, TAG, EVLOCK_OUT, LIMIT. For each payload: did the server run the handler, did the client refuse it, did the
transport drop? A payload the client refuses but the previous release delivers is a false positive.
"""
import json, os, time
from drv import *

TAG = os.environ.get("TAG", "new")
LIMIT = int(os.environ["LIMIT"])
BIGLOG = os.path.join(os.environ["EVLOCK_OUT"], "big.log")
res = {}


def biglines():
    return [json.loads(l) for l in open(BIGLOG).read().splitlines()] if os.path.exists(BIGLOG) else []


with sync_playwright() as p:
    b = launch(p); ctx = b.new_context(); page = ctx.new_page(); rec = Rec(); rec.attach(page)
    posts = []
    page.on("request", lambda r: r.method == "POST" and "_event" in r.url and posts.append(len(r.post_data_buffer or b"")))
    page.goto(BASE + "/big"); wait_hydrated(page)
    res["transport"] = "websocket" if any(w[1] == "open" and "_event" in w[2] for w in rec.ws) else "polling"
    res["maxPayload announced"] = page.evaluate("() => null")

    def send(n, ch="x", settle=4.0):
        page.evaluate("([ch, n]) => { window.__mk = () => ch.repeat(n); }", [ch, n])
        c0, b0, w0, p0 = len(rec.console), len(biglines()), len(rec.ws), len(posts)
        page.click("#script")
        t0 = time.monotonic(); arrived = None
        while time.monotonic() - t0 < settle:
            new = [l for l in biglines()[b0:] if l["what"] == "take"]
            if new:
                arrived = new[-1]; break
            time.sleep(0.05)
        page.wait_for_timeout(300)
        refused = [c[2][:150] for c in rec.console[c0:] if "too large to send" in c[2]]
        n0 = int(txt(page, "#n")); page.click("#inc")
        _, t = wait_txt(page, "#n", lambda s: s == str(n0 + 1), timeout=8)
        return {
            "chars": n, "utf8_bytes": n * len(ch.encode()), "server_ran": arrived is not None,
            "client_refused": refused[:1], "ws_sent>1k": [w[2] for w in rec.ws[w0:] if w[1] == "sent" and w[2] > 1000],
            "post_bodies>1k": [x for x in posts[p0:] if x > 1000], "ws_reopen": [w[1] for w in rec.ws[w0:] if w[1] in ("open", "close")],
            "other_console": [c[2][:160] for c in rec.console[c0:] if c[1] in ("error", "warning") and "too large" not in c[2]][:2],
            "alive_after_s": t,
        }

    res["under"] = send(LIMIT - 50_000)
    res["over"] = send(LIMIT + 50_000)
    lo, hi = LIMIT - 3000, LIMIT + 300
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if send(mid, settle=3.0)["server_ran"]:
            lo = mid
        else:
            hi = mid
    res["boundary largest arrived"] = send(lo, settle=3.0)
    res["boundary smallest not arrived"] = send(hi, settle=3.0)
    res["e-acute, 0.6*LIMIT chars (1.2*LIMIT utf-8 bytes)"] = send(int(LIMIT * 0.6), "é")
    res["e-acute, 0.45*LIMIT chars (0.9*LIMIT utf-8 bytes)"] = send(int(LIMIT * 0.45), "é")
    res["emoji, 0.3*LIMIT chars (1.2*LIMIT utf-8 bytes)"] = send(int(LIMIT * 0.3), "\U0001F600")
    res["emoji, 0.2*LIMIT chars (0.8*LIMIT utf-8 bytes)"] = send(int(LIMIT * 0.2), "\U0001F600")
    res["_capture"] = {"pageerrors": rec.errors, "bad_requests": rec.bad[:6]}
    b.close()
out(f"big2-{TAG}.json", res)
for k, v in res.items():
    print(k, "=>", json.dumps(v)[:640])
