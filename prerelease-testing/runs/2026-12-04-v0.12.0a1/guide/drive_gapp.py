import json, sys, time, httpx
from playwright.sync_api import sync_playwright
FP, BP = sys.argv[1], sys.argv[2]
URL = f"http://localhost:{FP}/"
def token(page):
    for _ in range(60):
        t = page.evaluate("() => { for (const k of Object.keys(sessionStorage)) if (k.toLowerCase().includes('token')) return [k, sessionStorage.getItem(k)]; return null }")
        if t: return t
        time.sleep(0.5)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ca, cb = b.new_context(), b.new_context()
    pa, pb = ca.new_page(), cb.new_page()
    logs = []
    for name, pg in (("A", pa), ("B", pb)):
        pg.on("console", lambda m, n=name: logs.append(f"{n} console.{m.type}: {m.text}"))
        pg.on("pageerror", lambda e, n=name: logs.append(f"{n} pageerror: {e}"))
        pg.goto(URL); pg.wait_for_selector("#message", timeout=120000)
    time.sleep(2)
    ka, ta = token(pa); kb, tb = token(pb)
    print("storage key", ka, "A", ta, "B", tb)
    print("A sessionStorage", pa.evaluate("() => Object.keys(sessionStorage)"), "localStorage", pa.evaluate("() => Object.keys(localStorage)"))
    print("A cookies", [(c["name"], c["httpOnly"], c["sameSite"], c["path"], c.get("domain")) for c in ca.cookies()])
    with httpx.Client(trust_env=False) as h:
        print("API poke A, no session:", h.get(f"http://localhost:{BP}/api/poke", params={"token": ta}).text)
        time.sleep(1); print("  A message:", pa.inner_text("#message"))
        print("API poke A, SYSTEM:", h.get(f"http://localhost:{BP}/api/poke", params={"token": ta, "system": 1}).text)
        time.sleep(1); print("  A message:", pa.inner_text("#message"))
    pb.fill("#other", ta); time.sleep(1)
    pb.click("#bc"); time.sleep(2); print("B broadcast:", pb.inner_text("#err"), "| A:", pa.inner_text("#message"))
    pb.click("#bcs"); time.sleep(2); print("B broadcast_system:", pb.inner_text("#err"), "| A:", pa.inner_text("#message"))
    pa.click("#bg"); time.sleep(2); print("A bg write outside:", pa.inner_text("#err"), "|", pa.inner_text("#progress"))
    print("\n".join(l for l in logs if "HydrateFallback" not in l and "vite" not in l and "DevTools" not in l))
    b.close()
