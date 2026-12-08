"""Item 4: names in scope for rx.call_script code (#7870); run on 0.11.0 and 0.12.0a1 and diff."""

import json
import sys
import time

from qa_lib import Session

url, outpath = sys.argv[1], sys.argv[2]
names = json.load(open("scope_names.json"))["all"]
SNIPPETS = [
    "window.location.pathname",
    "document.getElementById('counter') ? document.getElementById('counter').innerText : 'missing'",
    "localStorage.setItem('qa', '1'); localStorage.getItem('qa')",
    "sessionStorage.length >= 0",
    "window.scrollTo(0, 100); window.scrollY",
    "typeof navigator.clipboard.writeText",
    "document.title",
    "var qaVar = 5; qaVar * 2",
    "function qaFn() { return 7; } qaFn()",
    "let qaLet = 3; qaLet",
    "this === undefined",
    "typeof token === 'string' && token.length",
    "typeof getToken === 'function' ? getToken().length : 'no getToken'",
    "typeof refs === 'object' ? Object.keys(refs).length : 'no refs'",
    "typeof navigate === 'function' ? 'navigate fn' : typeof navigate",
    "JSON.stringify(params)",
    "socket && typeof socket.emit",
    "socket && socket.connected",
    "socket && socket.current && socket.current.connected",
    "typeof addEvents",
    "addEvents([ReflexEvent(window.__S + '.noop', {})]) !== undefined",
    "env.EVENT",
    "getBackendURL(env.EVENT).href",
    "new Cookies().get('x') === undefined",
    "io !== undefined",
    "event_queue.length",
    "isStateful()",
    "JSON5",
    "window.__reflex ? Object.keys(window.__reflex).join(',') : 'no window.__reflex'",
    "event && event.name",
    "useEffect !== undefined",
    "eventLoop !== undefined",
    "applyRestEvent !== undefined",
    "uploadFiles !== undefined",
    "queueEvents !== undefined",
    "ReflexEvent('x').name",
    "Object.keys(stateExports || {}).length",
    "await Promise.resolve(1)",
]
s = Session(url)
p = s.open("/")
full = p.evaluate("window.__Scope")
p.evaluate("([f, names]) => { window.__addEvents([window.__RE(f + '.check_names', {names})]); }", [full, names])
p.wait_for_function("document.getElementById('scope_result').innerText.length > 10", timeout=20000)
time.sleep(0.5)
typeof = json.loads(p.locator("#scope_result").inner_text().split("=", 1)[1])
prev = p.locator("#scope_result").inner_text()
p.evaluate("([f, snippets]) => { window.__addEvents([window.__RE(f + '.run_snippets', {snippets})]); }", [full, SNIPPETS])
for _ in range(50):
    time.sleep(0.2)
    if p.locator("#scope_result").inner_text() != prev:
        break
time.sleep(0.5)
raw = p.locator("#scope_result").inner_text().split("=", 1)[1]
try:
    snips = dict(zip(SNIPPETS, json.loads(raw)))
except Exception as e:  # noqa: BLE001
    snips = {"_raw": raw, "_err": str(e)}
json.dump({"typeof": typeof, "snippets": snips, "console": s.console, "unhandled": s.unhandled()}, open(outpath, "w"), indent=1)
print("defined:", sum(1 for v in typeof.values() if v != "undefined"), "of", len(typeof))
for k, v in snips.items():
    print(f"  {k[:70]:70} -> {v}")
s.close()
