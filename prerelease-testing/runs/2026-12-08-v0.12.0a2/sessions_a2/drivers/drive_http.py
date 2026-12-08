import sys, time
from playwright.sync_api import sync_playwright
URL = sys.argv[1]; HELLO = sys.argv[2]
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    c = b.new_context(); pg = c.new_page()
    logs, resp = [], []
    pg.on("console", lambda m: logs.append(f"console.{m.type}: {m.text}"))
    pg.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
    pg.on("response", lambda r: resp.append(f"{r.status} {r.request.method} {r.url}") if ("_reflex" in r.url or "_upload" in r.url or r.status >= 400) else None)
    pg.goto(URL); pg.wait_for_selector("#counter", timeout=60000); time.sleep(3)
    for _ in range(3): pg.click("#inc"); time.sleep(0.3)
    time.sleep(1); print("before reload:", pg.inner_text("#counter"))
    print("cookies:", [(x["name"], x["secure"], x["sameSite"]) for x in c.cookies()])
    pg.set_input_files("#up input[type=file]", HELLO); time.sleep(0.5)
    pg.click("#dou"); time.sleep(3); print("after upload:", pg.inner_text("#files"))
    pg.click("#bg"); time.sleep(2); print("bg:", pg.inner_text("#err"))
    pg.reload(); pg.wait_for_selector("#counter", timeout=60000); time.sleep(3)
    print("after reload:", pg.inner_text("#counter"))
    print("\n".join(resp)); print("\n".join(l for l in logs if "HydrateFallback" not in l))
    b.close()
