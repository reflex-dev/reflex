"""Drive the otelwf app in Chromium: click every button, record console + network.

usage: $SB/envs/driver/bin/python drive.py <url> <outdir> [steps...]
steps default: ping warn boom start_job deliver split doomed small big
Writes <outdir>/browser.json (console messages, failed requests, posts to the collector).
"""

import json
import os
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

OTLP_PORT = os.environ.get("QA_OTLP_PORT", "8848")  # the local OTLP receiver (quickrun.sh)

url, out = sys.argv[1], Path(sys.argv[2])
steps = sys.argv[3:] or "ping warn boom start_job deliver split doomed small big".split()
out.mkdir(parents=True, exist_ok=True)
log = {"console": [], "failed": [], "collector_posts": [], "last": {}, "toasts": {}}

with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page()
    page.on("console", lambda m: log["console"].append([round(time.time(), 2), m.type, m.text[:600]]))
    page.on("requestfailed", lambda r: log["failed"].append([r.url[:200], r.failure]))
    page.on(
        "response",
        lambda r: log["collector_posts"].append([round(time.time(), 2), r.request.method, r.url, r.status])
        if f":{OTLP_PORT}/" in r.url
        else (log["failed"].append([r.url[:200], r.status]) if r.status >= 400 else None),
    )
    page.goto(url)
    page.wait_for_selector("#ping")
    page.wait_for_function("() => document.querySelector('#count') && window.__reflex_otel !== undefined || true")
    time.sleep(2)
    for s in steps:
        if s.startswith("sleep"):
            time.sleep(float(s[5:]))
            continue
        page.click(f"#{s}")
        time.sleep(1.5 if s != "start_job" else 4)
        log["last"][s] = page.inner_text("#last")
        toasts = page.locator("[data-sonner-toast]").all_inner_texts()
        if toasts:
            log["toasts"][s] = toasts
        if s == "big":
            page.screenshot(path=str(out / "after_big.png"))
    log["has_otel_hook"] = page.evaluate("() => typeof window.__reflex_otel")
    time.sleep(6)  # let the browser batch exporter flush
    b.close()

(out / "browser.json").write_text(json.dumps(log, indent=1))
print(json.dumps({k: v for k, v in log.items() if k != "console"}, indent=1))
print("console:")
for c in log["console"]:
    print(" ", c)
