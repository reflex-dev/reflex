"""Which multipart shapes give the 500? usage: empty_filename_variants.py <frontend_base> <backend_base> <out.json>
Gets real creds (token + session cookie) from one browser upload on /up, then POSTs raw multipart bodies:
- httpx files=[('files', ('', b'hello'))]
- raw part with filename="" (explicit empty)
- raw part with NO filename parameter (a plain form field named 'files')
- raw part filename="x.txt" (control)
"""
import json, sys, time
import httpx
from playwright.sync_api import sync_playwright

fe, be, out = sys.argv[1].rstrip("/"), sys.argv[2].rstrip("/"), sys.argv[3]
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    got = {}
    pg.on("request", lambda r: "/_upload" in r.url and got.update(r.all_headers()))
    pg.goto(fe + "/up")
    pg.wait_for_function("document.querySelector('#status')?.textContent === 'idle'", timeout=180000)
    time.sleep(1.5)
    pg.set_input_files("#u1 input[type=file]", [{"name": "x.txt", "mimeType": "text/plain", "buffer": b"x"}])
    pg.click("#btn_buf")
    pg.wait_for_function("document.querySelector('#status').textContent !== 'idle'", timeout=30000)
    b.close()
hdr = {"reflex-client-token": got["reflex-client-token"], "reflex-event-handler": got["reflex-event-handler"]}
if got.get("cookie"):
    hdr["cookie"] = got["cookie"]
res = {"creds": {k: bool(v) for k, v in hdr.items()}}
with httpx.Client(timeout=30) as c:
    r = c.post(be + "/_upload", headers=hdr, files=[("files", ("", b"hello", "text/plain"))])
    res["httpx_empty_name"] = {"status": r.status_code, "body": r.text[:200], "sent_disposition": [l for l in r.request.read().split(b"\r\n") if l.lower().startswith(b"content-disposition")][0].decode()}
    for tag, disp in (("raw_filename_empty", b'form-data; name="files"; filename=""'),
                      ("raw_no_filename", b'form-data; name="files"'),
                      ("raw_filename_ok", b'form-data; name="files"; filename="x.txt"')):
        body = b"--BOUND\r\nContent-Disposition: " + disp + b"\r\nContent-Type: text/plain\r\n\r\nhello\r\n--BOUND--\r\n"
        r = c.post(be + "/_upload", headers={**hdr, "content-type": "multipart/form-data; boundary=BOUND"}, content=body)
        res[tag] = {"status": r.status_code, "body": r.text[:200]}
json.dump(res, open(out, "w"), indent=1)
print(json.dumps(res, indent=1))
