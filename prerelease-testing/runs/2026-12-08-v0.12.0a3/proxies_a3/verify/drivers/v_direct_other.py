"""Direct load of <base>/other (no client-side navigation): final URL, other page rendered, inc works, reload keeps it."""
import sys
from playwright.sync_api import sync_playwright

base = sys.argv[1].rstrip("/")
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--ignore-certificate-errors", "--no-proxy-server"])
    pg = b.new_context(ignore_https_errors=True).new_page()
    cons, bad = [], []
    pg.on("console", lambda m: cons.append(f"[{m.type}] {m.text[:160]}") if m.type in ("error", "warning") else None)
    pg.on("response", lambda r: bad.append(f"{r.status} {r.url}") if r.status >= 300 else None)
    pg.goto(base + "/other")
    pg.wait_for_selector("#ocount", timeout=15000)
    pg.wait_for_timeout(2500)
    pg.click("#oinc"); pg.click("#oinc")
    pg.wait_for_timeout(1500)
    print("final_url:", pg.url, "| ocount:", pg.inner_text("#ocount"))
    pg.reload(); pg.wait_for_timeout(3000)
    print("after_reload_url:", pg.url, "| ocount:", pg.inner_text("#ocount"))
    print("3xx/4xx:", [x for x in bad if "favicon" not in x][:6])
    print("console:", cons[:5])
    b.close()
