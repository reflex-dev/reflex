"""Cancel an upload mid-way (rx.cancel_upload) while another client works.

usage: cancel_two.py <base_url> <btn_buf|btn_chunk> <out.json> <shot_prefix> <bigfile> <smallfile>
A: throttled (CDP uploadThroughput 2 MB/s) upload of bigfile, cancel after 3 s, then a small upload.
B: separate context, bumps the counter 5x and does a small buffered upload while A uploads.
"""
import json, sys, time
from playwright.sync_api import sync_playwright

base, btn, out, shot, big, small = sys.argv[1:]
res = {"A": {"console": [], "upload": []}, "B": {"console": [], "upload": []}}


def page_for(b, who):
    ctx = b.new_context()
    pg = ctx.new_page()
    r = res[who]
    pg.on("console", lambda m: r["console"].append(f"{m.type}: {m.text}"))
    pg.on("pageerror", lambda e: r["console"].append(f"pageerror: {e}"))
    pg.on("requestfailed", lambda q: "/_upload" in q.url and r["upload"].append(f"FAILED {q.failure}"))
    pg.on("response", lambda q: "/_upload" in q.url and r["upload"].append(f"{q.status}"))
    pg.goto(base.rstrip("/") + "/up")
    pg.wait_for_function("document.querySelector('#status')?.textContent === 'idle'", timeout=180000)
    time.sleep(1.5)
    return ctx, pg


def toasts(pg):
    return pg.locator("[data-sonner-toast]").all_inner_texts()


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctxA, A = page_for(b, "A")
    ctxB, B = page_for(b, "B")
    cdp = ctxA.new_cdp_session(A)
    cdp.send("Network.enable")
    cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": 2_000_000})
    A.set_input_files("#u1 input[type=file]", [big])
    t0 = time.time()
    A.click(f"#{btn}")
    # B works while A uploads
    for _ in range(5):
        B.click("#bump")
        time.sleep(0.2)
    B.set_input_files("#u1 input[type=file]", [small])
    B.click("#btn_buf")
    time.sleep(max(0, 3 - (time.time() - t0)))
    res["A"]["progress_before_cancel"] = A.inner_text("#progress")
    A.click("#btn_cancel")
    time.sleep(1)
    res["A"]["toasts_after_cancel"] = toasts(A)
    time.sleep(2)
    res["A"]["status_after_cancel"] = A.inner_text("#status")
    res["A"]["progress_after_cancel"] = A.inner_text("#progress")
    A.screenshot(path=f"{shot}_A_after_cancel.png")
    try:
        B.wait_for_function("document.querySelector('#count').textContent === '5' && document.querySelector('#status').textContent !== 'idle'", timeout=30000)
    except Exception as e:
        res["B"]["wait_error"] = str(e).splitlines()[0]
    res["B"]["count"] = B.inner_text("#count")
    res["B"]["status"] = B.inner_text("#status")
    # A again, unthrottled, small upload + bump: state not stuck?
    cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1})
    A.click("#bump")
    A.set_input_files("#u1 input[type=file]", [small])
    A.click("#btn_buf")
    try:
        A.wait_for_function("document.querySelector('#status').textContent.includes('buffered') && document.querySelector('#count').textContent === '1'", timeout=30000)
    except Exception as e:
        res["A"]["wait_error"] = str(e).splitlines()[0]
    res["A"]["status_final"] = A.inner_text("#status")
    res["A"]["count_final"] = A.inner_text("#count")
    A.screenshot(path=f"{shot}_A_final.png")
    b.close()
json.dump(res, open(out, "w"), indent=1)
print(json.dumps(res, indent=1))
