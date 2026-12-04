"""Item 3: await rx.call_script / call_function / run_script in background handlers (#7955)."""

import sys
import time

from qa_lib import Session, dump

url = sys.argv[1]
which = sys.argv[2] if len(sys.argv) > 2 else "all"
s = Session(url)
p = s.open("/")
out = {}

CASES = [
    ("1+1", "default", "call_script"),
    ("({a: 1, b: [1, 2], c: undefined, d: null})", "default", "call_script"),
    ("undefined", "default", "call_script"),
    ("'str ✓'", "default", "call_script"),
    ("[1, 'a', true, null]", "default", "call_script"),
    ("NaN", "default", "call_script"),
    ("new Date(0)", "default", "call_script"),
    ("new Map([[1, 2]])", "default", "call_script"),
    ("new Promise((r) => setTimeout(() => r({late: 1}), 500))", "default", "call_script"),
    ("throw new Error('kaboom')", "default", "call_script"),
    ("missing_function()", "default", "call_script"),
    ("Promise.reject(new TypeError('rej'))", "default", "call_script"),
    ("Promise.reject('plain string')", "default", "call_script"),
    ("document.body", "default", "call_script"),
    ("window", "default", "call_script"),
    ("() => 1", "default", "call_script"),
    ("Symbol('x')", "default", "call_script"),
    ("BigInt(1)", "default", "call_script"),
    ("'x'.repeat(1200000)", "default", "call_script"),
    ("(() => { const o = {}; let c = o; for (let i = 0; i < 3000; i++) { c.a = {}; c = c.a; } return o; })()", "default", "call_script"),
    ("(() => { const o = {}; o.self = o; return o; })()", "default", "call_script"),
    ("new Promise(() => {})", "1", "call_script"),
    ("() => 5", "default", "call_function"),
    ("async () => 7", "default", "call_function"),
    ("() => { throw new RangeError('fn err'); }", "default", "call_function"),
    ("window.innerWidth", "default", "run_script"),
    ("new Promise((r) => setTimeout(() => r('none-timeout'), 1500))", "none", "call_script"),
]
if which in ("all", "cases"):
    for code, t, kind in CASES:
        n = s.b_count()
        s.b("await_script", {"code": code, "t": t, "kind": kind})
        out[f"{kind}:{code[:60]}:t={t}"] = s.b_result(n, timeout=15)
    for h in ["await_inside_lock", "await_with_callback", "await_in_regular", "bad_timeout", "cb_style"]:
        n = s.b_count()
        s.b(h)
        out[h] = s.b_result(n, timeout=15)
    n = s.b_count()
    s.b("await_many", {"n": 50})
    out["await_many_50"] = s.b_result(n, timeout=30)
    p.click("#btn_measure")
    time.sleep(1.5)
    out["docs_viewport_demo"] = p.locator("#viewport").inner_text()

if which in ("all", "disconnect"):
    # navigate client-side mid-call: same socket, script keeps running
    n = s.b_count()
    s.b("await_script", {"code": "new Promise((r) => setTimeout(() => r('after-nav'), 2000))", "t": "10"})
    time.sleep(0.5)
    p.click("#link_other")
    p.wait_for_selector("text=other page")
    time.sleep(3)
    out["nav_mid_call_other_page_result"] = p.locator("#b_result").inner_text()
    p.click("#link_home")
    p.wait_for_function("window.__exposed === true && window.__sock && window.__sock.connected")
    time.sleep(0.5)
    # reload mid-call
    n = s.b_count()
    t0 = time.time()
    s.b("await_script", {"code": "new Promise((r) => setTimeout(() => r('late'), 8000))", "t": "20"})
    time.sleep(1.0)
    p.reload()
    p.wait_for_function("window.__exposed === true && window.__sock && window.__sock.connected", timeout=60000)
    out["reload_mid_call"] = s.b_result(n, timeout=30) + f" (wall {time.time() - t0:.1f}s)"
    # offline 3 s mid-call (grace period 5 s): result should still arrive
    n = s.b_count()
    t0 = time.time()
    s.b("await_script", {"code": "new Promise((r) => setTimeout(() => r('survived-offline'), 4000))", "t": "20"})
    time.sleep(0.5)
    s.ctx.set_offline(True)
    time.sleep(3)
    s.ctx.set_offline(False)
    out["offline_3s_mid_call"] = s.b_result(n, timeout=30) + f" (wall {time.time() - t0:.1f}s)"
    out["sock_connected_after_offline"] = p.evaluate("window.__sock && window.__sock.connected")
    # offline 9 s (> grace 5 s)
    n = s.b_count()
    t0 = time.time()
    s.b("await_script", {"code": "new Promise((r) => setTimeout(() => r('long-offline'), 2000))", "t": "30"})
    time.sleep(0.3)
    s.ctx.set_offline(True)
    time.sleep(9)
    s.ctx.set_offline(False)
    out["offline_9s_mid_call"] = s.b_result(n, timeout=40) + f" (wall {time.time() - t0:.1f}s)"
    # close a second tab mid-call; its result only shows in the server log
    p2 = s.new_page()
    s.open("/", page=p2)
    s.b("await_script", {"code": "new Promise((r) => setTimeout(() => r('closed-tab'), 6000))", "t": "30"}, page=p2)
    time.sleep(1.0)
    p2.close()
    out["closed_tab"] = "see server log QA| line for closed-tab"
    # two tabs concurrently
    p3 = s.new_page()
    s.open("/", page=p3)
    n1, n3 = s.b_count(), s.b_count(page=p3)
    s.b("await_script", {"code": "new Promise((r) => setTimeout(() => r('tab1'), 1500))", "t": "10"})
    s.b("await_script", {"code": "new Promise((r) => setTimeout(() => r('tab3'), 1500))", "t": "10"}, page=p3)
    out["two_tabs_tab1"] = s.b_result(n1, timeout=15)
    out["two_tabs_tab3"] = s.b_result(n3, timeout=15, page=p3)
    time.sleep(8)

out["unhandled"] = s.unhandled()
dump(out)
print("CONSOLE:")
for c in s.console:
    print(" ", c)
print("FAILED:", s.failed)
s.close()
