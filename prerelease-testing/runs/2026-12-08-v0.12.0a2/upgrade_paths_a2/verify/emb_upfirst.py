"""Verifier: mount the embedded app, upload BEFORE any host reload, report upload status and session POSTs."""
import json, sys, time
from qa import Rec, sync_playwright
HOST, OUT = sys.argv[1], sys.argv[2]
UP = "/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2/apps/verify_upgrade_paths_a2/run/up2.txt"
open(UP, "w").write("q" * 55)
R = {}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context(); rec = Rec(ctx, "E"); pg = ctx.new_page(); pg.goto(HOST)
    pg.wait_for_selector("#reflex-root #count", timeout=40000); time.sleep(4)
    pg.click("#inc"); time.sleep(1)
    R["count_after_inc1"] = pg.inner_text("#count")
    pg.set_input_files("#up1 input[type=file]", UP); time.sleep(0.3); pg.click("#send"); time.sleep(3)
    R["uploaded_no_reload"] = pg.inner_text("#uploaded")
    R["session_posts"] = [x["status"] for x in rec.requests if "/_reflex/session" in x["url"]]
    R["uploads"] = [x["status"] for x in rec.requests if "/_upload" in x["url"]]
    R["cookies"] = [c["name"] for c in ctx.cookies()]
    R["console"] = sorted({c[:200] for c in rec.console if "[debug]" not in c})
    b.close()
json.dump(R, open(OUT, "w"), indent=1); print(json.dumps(R, indent=1))
