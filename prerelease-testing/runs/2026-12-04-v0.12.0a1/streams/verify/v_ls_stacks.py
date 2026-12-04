"""Verifier: localStorage blocked; record the caller of every localStorage access (first stack frame outside the init script)."""

import json
import sys
import time

from qa_lib import Session

url = sys.argv[1]
BLOCK = """
window.__lsStacks = [];
Object.defineProperty(window, 'localStorage', {configurable: true, get() {
  window.__lsStacks.push((new Error().stack || '').split('\\n').slice(2, 4).join(' | '));
  throw new DOMException("Failed to read the 'localStorage' property from 'Window': Access is denied for this document.", 'SecurityError');
}});
"""
s = Session(url, init_extra=BLOCK)
p = s.page
p.goto(url + "/")
time.sleep(8)
stacks = p.evaluate("window.__lsStacks")
print("exposed:", p.evaluate("!!window.__exposed"), "connected:", p.evaluate("!!(window.__sock && window.__sock.connected)"))
print(json.dumps(sorted(set(x.replace(url, "") for x in stacks)), indent=1))
s.close()
