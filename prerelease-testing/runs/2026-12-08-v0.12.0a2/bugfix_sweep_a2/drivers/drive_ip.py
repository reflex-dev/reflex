"""#7880 e2e: for each X-Forwarded-For value, inject it via hdrproxy and read router.session.client_ip.

usage: driver/bin/python drive_ip.py <proxy_url> <headers_json_file> <case>...
each case: XFF value, or 'JSON:{...}' for a full header dict.
"""

import json
import sys
import time

from qa import Rec, launch, sync_playwright, wait_text

URL, HF = sys.argv[1], sys.argv[2]
with sync_playwright() as p:
    b = launch(p)
    for case in sys.argv[3:]:
        hdrs = json.loads(case[5:]) if case.startswith("JSON:") else {"X-Forwarded-For": case}
        json.dump(hdrs, open(HF, "w"))
        ctx = b.new_context()
        rec = Rec(ctx, "ip")
        pg = ctx.new_page()
        pg.goto(URL)
        wait_text(pg, "#heading", "cliapp index", 60)
        ip = None
        end = time.time() + 15
        while time.time() < end:
            ip = pg.inner_text("#ip").strip()
            if ip:
                break
            time.sleep(0.3)
        errs = [m for m in rec.console if "error" in m.lower()][:3]
        print(f"CASE {hdrs} -> client_ip={ip!r} console_errors={errs}")
        ctx.close()
    b.close()
