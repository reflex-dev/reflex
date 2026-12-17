"""Load pages in Chromium; dump <head> order, execution order, console, failed requests.

usage: head_probe.py <base_url> <tag> <outdir> [paths...]
Also saves the raw HTML (no JS) of each path via httpx.
"""
import json
import sys
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

base, tag, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
paths = sys.argv[4:] or ["/", "/metapage", "/grid"]
out.mkdir(parents=True, exist_ok=True)
HEAD_JS = """() => Array.from(document.head.children).map(e => {
  const a = e.getAttribute('name') || e.getAttribute('src') || e.getAttribute('href') || e.getAttribute('rel') || '';
  let t = e.tagName.toLowerCase();
  if (t === 'script') t += (e.type ? '[' + e.type + ']' : '') + (e.src ? '' : ':' + e.textContent.slice(0, 50));
  return t + ' ' + a;
})"""
result = {}
with sync_playwright() as p:
    b = p.chromium.launch()
    for path in paths:
        raw = httpx.get(base + path, timeout=30, follow_redirects=True).text
        (out / f"{tag}{path.replace('/', '_') or '_root'}.html").write_text(raw)
        ctx = b.new_context()
        page = ctx.new_page()
        logs, failed = [], []
        page.on("console", lambda m: logs.append(f"{m.type}: {m.text}"))
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.on("requestfailed", lambda r: failed.append(f"{r.url} {r.failure}"))
        page.on("response", lambda r: r.status >= 400 and failed.append(f"{r.status} {r.url}"))
        page.goto(base + path, wait_until="networkidle")
        page.wait_for_timeout(1500)
        result[path] = {
            "head": page.evaluate(HEAD_JS),
            "order": page.evaluate("() => window.__order"),
            "runtime_config": page.evaluate("() => window.RUNTIME_CONFIG"),
            "pluginAModulesSeen": page.evaluate("() => window.__pluginAModulesSeen"),
            "title": page.title(),
            "console": logs,
            "failed": failed,
        }
        ctx.close()
    b.close()
(out / f"{tag}_head.json").write_text(json.dumps(result, indent=1))
print(json.dumps(result, indent=1))
