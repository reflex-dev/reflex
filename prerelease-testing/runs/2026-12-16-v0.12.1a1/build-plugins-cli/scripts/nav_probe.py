"""Client-side navigation keeps head scripts executed once; state works. usage: nav_probe.py <base>"""
import json, sys
from playwright.sync_api import sync_playwright

base = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(); logs = []
    page.on("console", lambda m: m.type in ("error", "warning") and logs.append(f"{m.type}: {m.text}"))
    page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
    page.goto(base + "/", wait_until="networkidle")
    page.click("#inc"); page.click("#inc")
    page.wait_for_function("document.querySelector('#counter').textContent === '2'", timeout=10000)
    page.click("#nav-metapage"); page.wait_for_url("**/metapage")
    page.wait_for_timeout(800)
    r = {
        "order_after_nav": page.evaluate("() => window.__order"),
        "metas": page.evaluate("() => Array.from(document.querySelectorAll('meta[name]')).map(m => m.name)"),
        "title": page.title(),
        "plugin_scripts": page.evaluate("() => document.querySelectorAll('script[src=\"/runtime-config.js\"]').length"),
    }
    page.click("#nav-home"); page.wait_for_timeout(800)
    r["metas_after_back_home"] = page.evaluate("() => Array.from(document.querySelectorAll('meta[name]')).map(m => m.name)")
    r["console_err_warn"] = logs
    print(json.dumps(r, indent=1)); b.close()
