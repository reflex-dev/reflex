"""Verifier: localStorage blocked; open '/', wait, report whether on_mount call_script ran and the socket connected."""

import sys
import time

from qa_lib import Session

url = sys.argv[1]
BLOCK = """
window.__storageHits = 0;
Object.defineProperty(window, 'localStorage', {configurable: true, get() { window.__storageHits++; throw new DOMException("Failed to read the 'localStorage' property from 'Window': Access is denied for this document.", 'SecurityError'); }});
""" if len(sys.argv) < 3 else ""
s = Session(url, init_extra=BLOCK)
p = s.page
p.goto(url + "/")
time.sleep(8)
print("exposed (on_mount call_script ran):", p.evaluate("!!window.__exposed"))
print("socket connected:", p.evaluate("!!(window.__sock && window.__sock.connected)"))
print("counter:", p.locator("#counter").inner_text(timeout=3000))
try:
    p.click("#btn_count", timeout=3000)
    time.sleep(2)
    print("clicks after click:", p.locator("#clicks").inner_text(timeout=3000))
except Exception as e:  # noqa: BLE001
    print("click err", str(e)[:200])
print("errors:", [c.split("\n")[0][:200] for c in s.console if c.startswith("[error]") and "React.Fragment" not in c][:6])
print("unhandled:", len(s.unhandled()), s.unhandled()[:2])
s.close()
