"""Cross-tab: two tabs of one browser session with a short ttl; both must keep their own state until max_age, and renewals should be
shared (about one session POST per refresh interval for the session, not one per tab).
usage: python d_crosstab.py <url>   (server: QA_TTL=30 QA_REFRESH=10 QA_MAX_AGE=120)"""
import sys
import time

from playwright.sync_api import sync_playwright

URL = sys.argv[1]
t0 = time.time()
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context()
    posts, bad, console = [], [], []
    ctx.on("request", lambda r: posts.append(round(time.time() - t0, 1)) if "/_reflex/session" in r.url else None)
    ctx.on("response", lambda r: bad.append(f"{r.status} {r.url}") if r.status >= 400 and "favicon" not in r.url else None)
    tabs = []
    for n in (3, 5):
        pg = ctx.new_page()
        pg.on("console", lambda m: console.append(m.text[:160]))
        pg.goto(URL)
        time.sleep(4)
        for _ in range(n):
            pg.click("#inc"); time.sleep(0.2)
        tabs.append(pg)
    samples = []
    for _ in range(10):
        time.sleep(6)
        samples.append(f"t={time.time()-t0:4.0f}s " + "/".join(t.inner_text("#count") for t in tabs))
    print("samples (want 3/5):", " | ".join(samples))
    print(f"session POSTs ({len(posts)}):", posts)
    print("jar:", [(c["name"][:10], c["secure"]) for c in ctx.cookies()])
    print("bad:", bad[:5]); print("console:", [m for m in console if "Hey developer" not in m and "vite" not in m][:5])
    b.close()
