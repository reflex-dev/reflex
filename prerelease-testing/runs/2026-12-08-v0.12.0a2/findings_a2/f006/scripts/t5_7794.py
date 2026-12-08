"""Item 5: #7794 - call_script(callback)+queued state event then socket drop; blocked site storage."""

import json
import sys
import time

from qa_lib import Session, dump

url = sys.argv[1]
mode = sys.argv[2] if len(sys.argv) > 2 else "all"
out = {}


def responsive(page, timeout=5000):
    t0 = time.time()
    try:
        page.wait_for_function("true", timeout=timeout)
        return f"responsive ({(time.time() - t0) * 1000:.0f} ms)"
    except Exception as e:  # noqa: BLE001
        return f"FROZEN? {type(e).__name__}"


if mode in ("all", "drop"):
    for variant in (sys.argv[4].split(",") if len(sys.argv) > 4 else ["engine_close", "offline", "manual_disconnect"]):
        s = Session(url)
        p = s.open("/")
        p.click("#btn_reset")
        time.sleep(0.5)
        p.click("#btn_7794")
        time.sleep(0.5)
        if variant == "engine_close":
            p.evaluate("() => window.__sock.io.engine.close()")
            time.sleep(0.3)
        elif variant == "manual_disconnect":
            p.evaluate("() => window.__sock.disconnect()")
        else:
            s.ctx.set_offline(True)
            time.sleep(2)
            s.ctx.set_offline(False)
        r = {"resp_after_drop": responsive(p)}
        time.sleep(4)
        r["resp_after_script"] = responsive(p)
        r["sock_connected"] = p.evaluate("() => !!(window.__sock && window.__sock.connected)") if "FROZEN" not in r["resp_after_script"] else "n/a"
        r["counter"] = p.locator("#counter").inner_text(timeout=3000)
        r["b_result"] = p.locator("#b_result").inner_text(timeout=3000)
        try:
            p.evaluate("() => { window.__addEvents([window.__RE(window.__S + '.increment', {})]); }")
            time.sleep(1.5)
            r["counter_after_extra_increment"] = p.locator("#counter").inner_text(timeout=3000)
            r["queue_len"] = p.evaluate("() => window.__eq_len")
        except Exception as e:  # noqa: BLE001
            r["clicks_after"] = f"ERR {e}"[:200]
        r["unhandled"] = s.unhandled() if "FROZEN" not in r["resp_after_script"] else "n/a"
        r["console_tail"] = [c for c in s.console if "Hey developer" not in c and "vite" not in c and "DevTools" not in c and "React.Fragment" not in c][-10:]
        out[f"drop:{variant}"] = r
        try:
            s.close()
        except Exception:  # noqa: BLE001
            pass

for blocked in (["localStorage", "sessionStorage"], ["sessionStorage"]):
  if mode not in ("all", "storage"):
    break
  if True:
    BLOCK = """
window.__storageHits = 0;
for (const name of %s) {
  Object.defineProperty(window, name, {configurable: true, get() { window.__storageHits++; throw new DOMException("Failed to read the '" + name + "' property from 'Window': Access is denied for this document.", 'SecurityError'); }});
}
""" % json.dumps(blocked)
    s = Session(url, init_extra=BLOCK)
    p = s.page
    p.goto(url + "/")
    time.sleep(6)
    r = {"resp": responsive(p)}
    try:
        r["storage_hits_6s"] = p.evaluate("window.__storageHits")
        r["exposed"] = p.evaluate("!!window.__exposed")
        r["body_text"] = p.locator("body").inner_text(timeout=3000)[:400]
        time.sleep(4)
        r["storage_hits_10s"] = p.evaluate("window.__storageHits")
        r["unhandled_count"] = len(s.unhandled())
        r["unhandled_sample"] = s.unhandled()[:3]
    except Exception as e:  # noqa: BLE001
        r["err"] = str(e)[:300]
    r["console_count"] = len(s.console)
    r["console_sample"] = s.console[:12]
    p.screenshot(path=sys.argv[3] + "_storage_blocked_" + "_".join(blocked) + ".png")
    out["storage_blocked:" + "+".join(blocked)] = r
    s.close()

dump(out)
