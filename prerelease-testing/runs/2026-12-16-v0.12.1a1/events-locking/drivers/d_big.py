"""#8234 in the browser (/big): events around the backend's message limit.

FP, TAG, EVLOCK_OUT, LIMIT (default 1000000 = REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE default).
"""
import json, os, time, tempfile
from drv import *

TAG = os.environ.get("TAG", "new")
LIMIT = int(os.environ.get("LIMIT", "1000000"))
OUTD = os.environ.get("DRV_OUT", "out")
FELOG = os.path.join(os.environ["EVLOCK_OUT"], "fe_exc.log")
BIGLOG = os.path.join(os.environ["EVLOCK_OUT"], "big.log")


def biglines():
    return [json.loads(l) for l in open(BIGLOG).read().splitlines()] if os.path.exists(BIGLOG) else []


def arrived_since(n0, what, timeout):
    """Wait for a new server-side record of `what`; return (record, secs) or (None, None)."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        new = [l for l in biglines()[n0:] if l["what"] == what]
        if new:
            return new[-1], round(time.monotonic() - t0, 2)
        time.sleep(0.05)
    return None, None
res = {}


def felines():
    return open(FELOG).read().splitlines() if os.path.exists(FELOG) else []


with sync_playwright() as p:
    b = launch(p); ctx = b.new_context()
    page = ctx.new_page(); rec = Rec(); rec.attach(page)
    dialogs = []
    page.on("dialog", lambda d: (dialogs.append(d.message[:300]), d.dismiss()))
    page.goto(BASE + "/big"); wait_hydrated(page)

    def toast():
        return page.evaluate("() => [...document.querySelectorAll('[data-sonner-toast]')].map(t => t.innerText)")

    def alive():
        n0 = int(txt(page, "#n")); page.click("#inc")
        v, t = wait_txt(page, "#n", lambda s: s == str(n0 + 1), timeout=6)
        return t is not None

    def script(n, ch="x", settle=6.0):
        """Send `ch`.repeat(n) through a call_script callback; report what arrived and what the page said."""
        page.evaluate("([ch, n]) => { window.__mk = () => ch.repeat(n); }", [ch, n])
        c0, f0, w0 = len(rec.console), len(felines()), len(rec.ws)
        b0 = len(biglines())
        page.click("#script")
        page.wait_for_timeout(700)
        early_toast = toast()
        v, t = arrived_since(b0, "take", settle)
        prev = "server never ran the handler"
        page.wait_for_timeout(400)
        sent = [w[2] for w in rec.ws[w0:] if w[1] == "sent" and w[2] > 1000]
        closes = [w[1] for w in rec.ws[w0:] if w[1] in ("close", "open")]
        r = {
            "arrived": t is not None, "got": v if t is not None else f"(unchanged: {prev[:40]})", "secs": t,
            "ws_frames_sent>1k": sent, "ws_open_close": closes,
            "console": [c[2][:260] for c in rec.console[c0:] if c[1] in ("error", "warning")],
            "toast": early_toast, "fe_exc": [json.loads(l)["msg"][:200] for l in felines()[f0:]],
        }
        r["alive_after"] = alive()
        return r

    res["under (900k x)"] = script(900_000)
    res["over (1.1M x)"] = script(1_100_000)
    page.screenshot(path=os.path.join(OUTD, f"big-over-{TAG}.png"))
    res["over again (toast dedupe / still alive)"] = script(1_100_000)
    # boundary: bisect the largest payload that arrives
    lo, hi = LIMIT - 2000, LIMIT + 200
    steps = []
    while hi - lo > 1:
        mid = (lo + hi) // 2
        r = script(mid, settle=4.0)
        steps.append((mid, r["arrived"], r["ws_frames_sent>1k"], bool(r["console"])))
        if r["arrived"]:
            lo = mid
        else:
            hi = mid
    res["boundary"] = {"largest_arrived_chars": lo, "smallest_not_arrived": hi, "steps": steps[-6:]}
    r = script(hi, settle=4.0)
    res["boundary first-refused detail"] = r
    # multi-byte: code points vs UTF-8 bytes vs UTF-16 units
    res["e-acute x 600k (600k code points, 1.2 MB utf-8)"] = script(600_000, "é")
    res["emoji x 400k (400k code points, 800k utf-16 units, 1.6 MB utf-8)"] = script(400_000, "\U0001F600")
    res["emoji x 600k (600k code points, 1.2M utf-16 units)"] = script(600_000, "\U0001F600")
    res["quote x 600k (JSON-escaped to 1.2M)"] = script(600_000, '"')
    res["newline x 600k (JSON-escaped to 1.2M)"] = script(600_000, "\n")

    # form submit
    def form(n):
        page.evaluate("n => { document.getElementById('blob').value = 'y'.repeat(n); }", n)
        c0, f0, b0 = len(rec.console), len(felines()), len(biglines())
        page.click("#send")
        page.wait_for_timeout(700)
        early_toast = toast()
        v, t = arrived_since(b0, "submit", 6)
        return {"arrived": t is not None, "got": v, "toast_at_700ms": early_toast, "console": [c[2][:260] for c in rec.console[c0:] if c[1] in ("error", "warning")], "toast": toast(), "fe_exc": [json.loads(l)["msg"][:160] for l in felines()[f0:]], "alive_after": alive(), "textarea_kept_len": page.evaluate("() => document.getElementById('blob').value.length")}

    res["form 900k"] = form(900_000)
    res["form 1.1M"] = form(1_100_000)

    # paste
    def paste(n):
        c0, f0, b0 = len(rec.console), len(felines()), len(biglines())
        page.evaluate("""n => { const dt = new DataTransfer(); dt.setData('text/plain', 'z'.repeat(n));
            document.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true })); }""", n)
        v, t = arrived_since(b0, "paste", 6)
        page.wait_for_timeout(400)
        return {"arrived": t is not None, "got": v, "console": [c[2][:260] for c in rec.console[c0:] if c[1] in ("error", "warning")], "toast": toast(), "fe_exc": [json.loads(l)["msg"][:160] for l in felines()[f0:]], "alive_after": alive()}

    res["paste 900k"] = paste(900_000)
    res["paste 1.1M"] = paste(1_100_000)

    # a chain with an oversized event in the middle
    page.evaluate("() => { window.__mk = () => 'x'.repeat(1100000); }")
    n0 = int(txt(page, "#n")); b0 = len(biglines()); page.click("#chain_big"); page.wait_for_timeout(3000)
    res["chain inc / big / inc"] = {"n+": int(txt(page, "#n")) - n0, "server_ran_take": bool(biglines()[b0:]), "alive_after": alive()}

    # awaited call_script result over the limit (existing check)
    for n in (900_000, 1_100_000):
        page.evaluate("n => { window.__mk = () => 'x'.repeat(n); }", n)
        c0 = len(rec.console)
        page.click("#await_big")
        v, t = wait_txt(page, "#got", lambda s: s == f"await:{n}" or s.startswith("await-exc"), timeout=9)
        res[f"awaited call_script {n}"] = {"got": v[:260], "secs": t, "console": [c[2][:200] for c in rec.console[c0:] if c[1] in ("error", "warning")], "alive_after": alive()}

    # upload goes over HTTP: 3 MB must pass
    f = os.path.join(tempfile.mkdtemp(), "three_mb.bin")
    open(f, "wb").write(b"u" * 3_000_000)
    page.set_input_files("#up input[type=file]", f)
    page.click("#do_upload")
    v, t = wait_txt(page, "#got", lambda s: s.startswith("upload:"), timeout=15)
    res["upload 3MB"] = {"got": v[:80], "secs": t}
    res["dialogs"] = dialogs
    res["_capture"] = {"pageerrors": rec.errors, "bad_requests": rec.bad}
    b.close()
out(f"big-{TAG}.json", res)
for k, v in res.items():
    print(k, "=>", json.dumps(v, ensure_ascii=True)[:900])
