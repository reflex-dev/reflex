"""Dev `reflex run` (no REFLEX_SECRET_KEY) restarted with tabs open: what does the dev console say, and does state/upload work after?
usage: python d_devrestart.py <url> <restart-cmd...>   (restart-cmd is run via the shell between the two phases)"""
import collections
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

from qa import token_of, wait_text

URL = sys.argv[1]
CMD = " ".join(sys.argv[2:])
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ca, cb = b.new_context(), b.new_context()
    tabs, cons, ups = {}, collections.defaultdict(list), collections.defaultdict(list)
    for name, ctx in (("A1", ca), ("A2", ca), ("B1", cb)):
        pg = ctx.new_page()
        pg.on("console", lambda m, n=name: cons[n].append(f"[{m.type}] {m.text}"[:200]))
        pg.on("response", lambda r, n=name: ups[n].append(r.status) if "/_upload" in r.url else None)
        pg.goto(URL); wait_text(pg, "#count", "0", 60); time.sleep(1)
        pg.click("#inc"); pg.click("#inc")
        tabs[name] = pg
    time.sleep(2)
    n0 = {k: len(v) for k, v in cons.items()}
    print("before restart", {k: (pg.inner_text("#count"), token_of(pg)[:8]) for k, pg in tabs.items()})
    print("restart:", subprocess.run(CMD, shell=True, capture_output=True, text=True).stdout.strip().splitlines()[-1:])
    time.sleep(25)
    for k, pg in tabs.items():
        pg.click("#inc")
    time.sleep(2)
    print("after restart + 1 click", {k: (pg.inner_text("#count"), token_of(pg)[:8]) for k, pg in tabs.items()})
    for k, pg in tabs.items():
        want = pg.inner_text("#count").strip()
        pg.reload(); got = wait_text(pg, "#count", want, 10)
        if got != want:
            time.sleep(3); got = pg.inner_text("#count").strip()
        pg.set_input_files("#up1 input[type=file]", sys.argv[0]); pg.click("#send"); time.sleep(1.5)
        print(k, "reload kept" if got == want else f"reload LOST ({want} -> {got})", "uploads", ups[k])
    for k in tabs:
        print(k, "console after restart:", dict(collections.Counter(m for m in cons[k][n0[k]:] if "vite" not in m and "DevTools" not in m and "Hey developer" not in m)))
    b.close()
