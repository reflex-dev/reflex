"""One tab, N sequential buffered + chunked uploads (multi-worker session check). usage: many_uploads.py <base> <n>"""
import sys, time
from playwright.sync_api import sync_playwright

base, n = sys.argv[1], int(sys.argv[2])
codes = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("response", lambda r: "/_upload" in r.url and codes.append(r.status))
    pg.goto(base + "/up")
    pg.wait_for_function("document.querySelector('#status')?.textContent === 'idle'", timeout=180000)
    time.sleep(1.5)
    for i in range(n):
        btn = "#btn_buf" if i % 2 == 0 else "#btn_chunk"
        pg.set_input_files("#u1 input[type=file]", [{"name": f"f{i}.txt", "mimeType": "text/plain", "buffer": b"z" * (i + 1)}])
        before = len(codes)
        pg.click(btn)
        pg.wait_for_function(f"document.querySelector('#status').textContent.includes('f{i}.txt')", timeout=20000)
    print("codes", codes, "toasts", pg.locator("[data-sonner-toast]").all_inner_texts())
    b.close()
