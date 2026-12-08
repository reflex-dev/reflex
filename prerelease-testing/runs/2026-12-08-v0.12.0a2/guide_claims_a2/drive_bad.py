"""visit /bad-* pages, print rendered text + console + page errors. usage: drive_bad.py <base> case1,case2"""
import sys, time
from playwright.sync_api import sync_playwright
base, cases = sys.argv[1], sys.argv[2].split(",")
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    for c in cases:
        ctx = b.new_context(); pg = ctx.new_page(); logs = []
        pg.on("console", lambda m: logs.append(f"{m.type}: {m.text[:300]}") if "Hey developer" not in m.text else None)
        pg.on("pageerror", lambda e: logs.append(f"pageerror: {str(e)[:300]}"))
        pg.goto(f"{base}/bad-{c}"); pg.wait_for_selector("#bad", timeout=120000); time.sleep(3)
        print(f"== {c}: #bad text={pg.text_content('#bad')!r}")
        for l in logs: print("   ", l)
        ctx.close()
    b.close()
