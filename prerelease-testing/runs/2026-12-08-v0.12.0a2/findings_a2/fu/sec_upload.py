"""Session-checked uploads + hostile filenames (CMP-01) against a running upapp.

usage: sec_upload.py <frontend_base> <backend_base> <out.json>
Two browser contexts (A, B) each do one real upload on /up; their /_upload request headers
(cookie, reflex-client-token, reflex-event-handler) are captured. Then raw multipart POSTs with httpx:
A's token with A's cookie, with B's cookie, with no cookie; then hostile filenames with A's creds.
"""
import json, sys, time
import httpx
from playwright.sync_api import sync_playwright

fe, be, out = sys.argv[1].rstrip("/"), sys.argv[2].rstrip("/"), sys.argv[3]
res = {}
creds = {}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    for who in ("A", "B"):
        ctx = b.new_context()
        pg = ctx.new_page()
        got = {}
        pg.on("request", lambda r, got=got: "/_upload" in r.url and got.update(r.all_headers()))
        pg.goto(fe + "/up")
        pg.wait_for_function("document.querySelector('#status')?.textContent === 'idle'", timeout=180000)
        time.sleep(1.5)
        pg.set_input_files("#u1 input[type=file]", [{"name": "x.txt", "mimeType": "text/plain", "buffer": b"x"}])
        pg.click("#btn_buf")
        pg.wait_for_function("document.querySelector('#status').textContent !== 'idle'", timeout=30000)
        creds[who] = {"cookie": got.get("cookie"), "token": got.get("reflex-client-token"), "handler": got.get("reflex-event-handler")}
        res[f"browser_{who}_status"] = pg.inner_text("#status")
    b.close()

res["creds_present"] = {k: {kk: bool(vv) for kk, vv in v.items()} for k, v in creds.items()}
A, B = creds["A"], creds["B"]


def post(token, cookie, filename="ok.txt", data=b"hello", handler=None):
    headers = {"reflex-client-token": token, "reflex-event-handler": handler or A["handler"]}
    if cookie:
        headers["cookie"] = cookie
    with httpx.Client(timeout=30) as c:
        r = c.post(be + "/_upload", headers=headers, files=[("files", (filename, data, "text/plain"))])
    return {"status": r.status_code, "body": r.text[:400]}


res["A_token_A_cookie"] = post(A["token"], A["cookie"])
res["A_token_B_cookie"] = post(A["token"], B["cookie"])
res["A_token_no_cookie"] = post(A["token"], None)
res["unknown_token_no_cookie"] = post("0000-not-a-token", None)
hostile = ["../evil.txt", "../../evil2.txt", "/etc/abs.txt", "..", "...", "....", ".", "  spaced  name .txt",
           "ünï/../../x.txt", "..\\..\\win.txt", "a/b/c.txt", "C:\\Windows\\win.ini", "\x00nul.txt", "/", ""]
res["hostile"] = {repr(n): post(A["token"], A["cookie"], filename=n) for n in hostile}
json.dump(res, open(out, "w"), indent=1, ensure_ascii=False)
print(json.dumps(res, indent=1, ensure_ascii=False))
