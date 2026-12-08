"""Verifier: print the full request headers (incl. Origin/Cookie/Sec-Fetch-*) of the grid's data requests on <url>/model.
Usage: driver/bin/python -I req_headers.py <frontend_url> <out_json>"""
import json, sys, time
from playwright.sync_api import sync_playwright

assert "/envs/driver/" in sys.executable, sys.executable
U, OUT = sys.argv[1].rstrip("/"), sys.argv[2]
out = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_context().new_page()
    def on_resp(r):
        if "wrapper-data" in r.url:
            h = r.request.all_headers()
            out.append({"url": r.url[:80], "status": r.status, "origin": h.get("origin"), "sec-fetch-site": h.get("sec-fetch-site"),
                        "sec-fetch-mode": h.get("sec-fetch-mode"), "cookie_names": [c.split("=")[0].strip() for c in h.get("cookie", "").split(";") if c]})
    pg.on("response", on_resp)
    pg.goto(U + "/model"); time.sleep(8)
    b.close()
json.dump(out, open(OUT, "w"), indent=1); print(json.dumps(out, indent=1))
