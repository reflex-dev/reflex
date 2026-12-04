"""Verifier: block ONLY window.localStorage (getter throws SecurityError, as Chromium does with site data blocked)."""

import json
import sys
import time

from qa_lib import Session

url, shot = sys.argv[1], sys.argv[2]
path = sys.argv[3] if len(sys.argv) > 3 else "/"
BLOCK = """
window.__storageHits = 0;
Object.defineProperty(window, 'localStorage', {configurable: true, get() { window.__storageHits++; throw new DOMException("Failed to read the 'localStorage' property from 'Window': Access is denied for this document.", 'SecurityError'); }});
"""
s = Session(url, init_extra=BLOCK)
p = s.page
p.goto(url + path)
time.sleep(8)
noise = ("Hey developer", "vite", "DevTools")
r = {
    "body_text": p.locator("body").inner_text(timeout=3000)[:300],
    "storage_hits": p.evaluate("window.__storageHits"),
    "unhandled": len(s.unhandled()),
    "errors": [c.split("\n")[0][:220] for c in s.console if c.startswith("[error]") and not any(x in c for x in noise)][:8],
    "error_count": sum(1 for c in s.console if c.startswith("[error]")),
}
p.screenshot(path=shot)
print(json.dumps(r, indent=1))
s.close()
