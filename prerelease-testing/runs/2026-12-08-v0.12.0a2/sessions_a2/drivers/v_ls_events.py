"""Verifier: with localStorage blocked (and the ThemeProvider guarded in this .web copy), do events still round-trip?"""

import sys
import time

from qa_lib import Session

url = sys.argv[1]
BLOCK = """
window.__storageHits = 0;
Object.defineProperty(window, 'localStorage', {configurable: true, get() { window.__storageHits++; throw new DOMException("Failed to read the 'localStorage' property from 'Window': Access is denied for this document.", 'SecurityError'); }});
"""
s = Session(url, init_extra=(BLOCK if len(sys.argv) < 3 else ""))
p_wait = 3
p = s.page
p.goto(url + "/mini")
p.wait_for_selector("#mini_ready", timeout=60000)
time.sleep(3)
p.click("#mini_token")
time.sleep(4)
print("callback results:", p.locator(".mini_out").all_inner_texts())
print("storage hits:", p.evaluate("window.__storageHits"))
print("errors:", [c.split("\n")[0][:200] for c in s.console if c.startswith("[error]")])
print("unhandled:", s.unhandled()[:3])
s.close()
