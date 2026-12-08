"""Item 1 (cont.): supersedes cancellation, socket drop mid-stream, dispatch while disconnected."""

import sys
import time

from qa_lib import Session, dump

url = sys.argv[1]
s = Session(url)
p = s.open("/")
out = {}
out["supersede"] = p.evaluate("""
async () => {
  const S = window.__S;
  const collect = async (st) => { const vals = []; try { for await (const v of st) vals.push(v); return {vals, cancelled: st.cancelled, ok: true}; } catch (e) { return {vals, cancelled: st.cancelled, ok: false, err: String(e.message || e)}; } };
  const s1 = window.__addEvents([window.__RE(S + '.superseding', {n: 1})]);
  await new Promise((r) => setTimeout(r, 700));
  const s2 = window.__addEvents([window.__RE(S + '.superseding', {n: 2})]);
  const to = new Promise((r) => setTimeout(() => r('DRIVER_TIMEOUT'), 10000));
  return await Promise.race([Promise.all([collect(s1), collect(s2)]), to]);
}
""")
for variant in ["engine_close", "offline_2s", "manual_disconnect"]:
    p.reload()
    p.wait_for_function("window.__exposed === true && window.__sock && window.__sock.connected", timeout=60000)
    p.evaluate("""() => {
      window.__mid = {state: 'pending', vals: []};
      const st = window.__addEvents([window.__RE(window.__S + '.slow', {secs: 4})]);
      (async () => { try { for await (const v of st) window.__mid.vals.push(v); window.__mid.state = 'resolved'; } catch (e) { window.__mid.state = 'rejected: ' + (e.message || e); } })();
    }""")
    time.sleep(0.6)
    t0 = time.time()
    if variant == "engine_close":
        p.evaluate("() => window.__sock.io.engine.close()")
    elif variant == "offline_2s":
        s.ctx.set_offline(True)
        time.sleep(2)
        s.ctx.set_offline(False)
    else:
        p.evaluate("() => window.__sock.disconnect()")
    for _ in range(80):
        if p.evaluate("window.__mid.state") != "pending":
            break
        time.sleep(0.1)
    out[f"mid_stream:{variant}"] = {"mid": p.evaluate("window.__mid"), "settled_after_s": round(time.time() - t0, 1)}
    time.sleep(5)
    out[f"mid_stream:{variant}"]["after_5s"] = p.evaluate("window.__mid")
    out[f"mid_stream:{variant}"]["connected"] = p.evaluate("window.__sock.connected")
# dispatch while manually disconnected
p.reload()
p.wait_for_function("window.__exposed === true && window.__sock && window.__sock.connected", timeout=60000)
p.evaluate("() => window.__sock.disconnect()")
time.sleep(0.5)
out["dispatch_while_disconnected"] = s.s("ret", {"kind": "int"}, timeout_ms=10000)
out["unhandled"] = s.unhandled()
dump(out)
print("CONSOLE:")
for c in s.console:
    if "Hey developer" in c or "vite" in c or "DevTools" in c or "React.Fragment" in c:
        continue
    print(" ", c)
s.close()
