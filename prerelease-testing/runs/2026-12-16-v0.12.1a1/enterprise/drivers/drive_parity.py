"""Parity of router.session over websocket (browser), rxe REST event API and MCP, + credential leak scan (ENT-16, DOC-14, #8187).

usage: driver/bin/python -I drive_parity.py <page_base> <backend_base> <label> [mcp]
  writes ../out/parity-<label>.json, ../shots/parity-<label>.png. MCP part needs an interpreter with `mcp`: it shells out to
  $SB/envs/<MCP_VENV>/bin/python -I mcp_part.py (default MCP_VENV=new-ent).
"""
import json, os, re, subprocess, sys, time
import httpx
from playwright.sync_api import sync_playwright

assert "/envs/driver/" in sys.executable, sys.executable
U, B, L = sys.argv[1].rstrip("/"), sys.argv[2].rstrip("/"), sys.argv[3]
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = f"{HERE}/../out"; SHOTS = f"{HERE}/../shots"
STATE = "reflex___state____state.parity___parity____parity_state"
res = {"label": L, "checks": [], "console": [], "page_errors": [], "bad_responses": [], "ws_frames": []}
def check(name, ok, detail=""):
    res["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)[:600]})
    print(("[PASS] " if ok else "[FAIL] ") + name + " " + str(detail)[:400], flush=True)

FORGED = os.environ.get("FORGE_BACKEND_URL")  # rewrite the CONNECT packet's backend_url (a raw client can send anything)
INIT = """
(() => {
  const forged = %s;
  if (!forged) return;
  const send = WebSocket.prototype.send;
  WebSocket.prototype.send = function (data) {
    if (typeof data === 'string' && data.startsWith('40')) {
      try { const i = data.indexOf('{'); const o = JSON.parse(data.slice(i)); o.backend_url = forged; data = data.slice(0, i) + JSON.stringify(o); window.__forged = data.slice(0, 300); } catch (e) { window.__forgeErr = String(e); }
    }
    return send.call(this, data);
  };
})();
""" % json.dumps(FORGED)

with sync_playwright() as p:
    br = p.chromium.launch()
    ctx = br.new_context()
    ctx.add_init_script(INIT)
    pg = ctx.new_page()
    pg.on("console", lambda m: res["console"].append(f"{m.type}: {m.text[:300]}"))
    pg.on("pageerror", lambda e: res["page_errors"].append(str(e)[:300]))
    pg.on("response", lambda r: r.status >= 400 and res["bad_responses"].append(f"{r.status} {r.request.method} {r.url[:200]}"))
    def on_ws(ws):
        ws.on("framesent", lambda f: res["ws_frames"].append(("sent", f if isinstance(f, str) else repr(f)[:200])))
        ws.on("framereceived", lambda f: res["ws_frames"].append(("recv", f if isinstance(f, str) else repr(f)[:200])))
    pg.on("websocket", on_ws)
    pg.goto(U + "/"); pg.wait_for_selector("#count", timeout=90000); time.sleep(2)
    pg.click("#probe")
    pg.wait_for_function("document.querySelector('#count').innerText === '1'", timeout=15000)
    time.sleep(0.5)
    seen_ws = json.loads(pg.inner_text("#seen"))
    res["seen_ws"] = seen_ws
    pg.click("#dl"); time.sleep(2)
    res["url_after_dl"] = pg.url
    res["forged_packet"] = pg.evaluate("window.__forged || null")
    pg.screenshot(path=f"{SHOTS}/parity-{L}.png")
    cookies = ctx.cookies(); res["cookies"] = [{k: c[k] for k in ("name", "httpOnly", "sameSite")} for c in cookies]
    html = pg.content()
    try:
        token = pg.evaluate("window.sessionStorage.getItem('token')")
    except Exception as e:  # page navigated away (forged backend_url download)
        token = None; res["token_read_error"] = str(e)[:200]
    res["tab_token_len"] = len(token or "")
    br.close()
cookie_vals = [c["value"] for c in cookies if len(c["value"]) > 8]
w = seen_ws[-1] if seen_ws else {}
check("ws: handler saw client_token", w.get("client_token_len", 0) > 0, w)
check("ws: no cookie/authorization header in router.headers", not w.get("cookie_header") and not w.get("authorization_header"), w.get("header_keys"))
bu = w.get("backend_url", "")
check("ws: backend_url has no userinfo/query/fragment", "@" not in bu and "?" not in bu and "#" not in bu, bu)
frames = "\n".join(f for _, f in res["ws_frames"])
check("ws frames: no session cookie value", not any(v in frames for v in cookie_vals), f"{len(res['ws_frames'])} frames, {len(cookie_vals)} cookie values")
check("ws frames: no 'cookie' header key", not re.search(r'"cookie"\s*:', frames, re.I), "")
dl_frames = [f for d, f in res["ws_frames"] if d == "recv" and ("download" in f or "f.txt" in f)]
res["dl_frames"] = [f[:600] for f in dl_frames]
# prerendered / raw HTML from the server (no browser state)
c = httpx.Client(timeout=30, trust_env=False)
raw_html = c.get(U + "/").text
check("prerendered HTML: no cookie value / token", not any(v in raw_html for v in cookie_vals) and (not token or token not in raw_html), len(raw_html))
check("DOM: no cookie value", not any(v in html for v in cookie_vals), "")

# REST
tr = c.post(B + "/_reflex/auth/token"); res["token_resp"] = tr.text[:400]
tok = tr.json()["access_token"]
H = {"Authorization": f"Bearer {tok}", "Cookie": "probe_cookie=SHOULD_NOT_LEAK", "reflex-backend-url": "http://user:pw@evil.example/", "X-Forwarded-For": "203.0.113.9"}
r = c.post(f"{B}/_reflex/event/{STATE.split('.')[-1]}/probe", headers=H, json={"tag": "rest"})
res["rest_probe"] = {"status": r.status_code, "body": r.text[:4000]}
r2 = c.post(f"{B}/_reflex/event/{STATE.split('.')[-1]}/dl", headers=H)
res["rest_dl"] = {"status": r2.status_code, "body": r2.text[:2000]}
st = c.post(B + "/_reflex/retrieve_state", headers={"Authorization": f"Bearer {tok}"})
res["rest_state"] = {"status": st.status_code, "body": st.text[:6000]}
rest_seen = None
try:
    body = st.json()
    def find(o):
        global rest_seen
        if isinstance(o, dict):
            for k, v in o.items():
                if k.startswith("seen") and isinstance(v, list): rest_seen = v
                find(v)
    find(body)
except Exception as e:
    res["rest_state_err"] = repr(e)
res["seen_rest"] = rest_seen
rv = (rest_seen or [{}])[-1]
check("REST: probe 200", r.status_code == 200, r.status_code)
check("REST: handler saw a client_token (server-side session)", rv.get("client_token_len", 0) > 0, rv)
check("REST: no cookie/authorization header reached the handler", not rv.get("cookie_header") and not rv.get("authorization_header"), rv.get("header_keys"))
check("REST: backend_url empty (no forged reflex-backend-url)", rv.get("backend_url", "") == "", rv.get("backend_url"))
alltext = r.text + r2.text + st.text
m = re.findall(r'"(client_token|session_id)"\s*:\s*"([^"]*)"', alltext)
check("REST bodies: client_token/session_id blank", all(v == "" for _, v in m) and m, m[:6])
check("REST bodies: no SHOULD_NOT_LEAK / bearer", "SHOULD_NOT_LEAK" not in alltext and tok not in alltext, "")

# MCP (separate interpreter with the mcp SDK)
mv = os.environ.get("MCP_VENV", "new-ent")
sb = HERE.split("/apps/")[0]
pr = subprocess.run([f"{sb}/envs/{mv}/bin/python", "-I", f"{HERE}/mcp_part.py", B, STATE, mv], capture_output=True, text=True, timeout=180)
res["mcp_stdout"] = pr.stdout[-6000:]; res["mcp_stderr"] = pr.stderr[-3000:]
try:
    mres = json.loads(pr.stdout.strip().splitlines()[-1])
except Exception as e:
    mres = {"error": repr(e)}
res["mcp"] = mres
mv_seen = (mres.get("seen") or [{}])[-1] if isinstance(mres.get("seen"), list) else {}
check("MCP: queue_event probe ok", bool(mres.get("seen")), str(mres)[:300])
check("MCP: handler saw a client_token", mv_seen.get("client_token_len", 0) > 0, mv_seen)
check("MCP: backend_url empty", mv_seen.get("backend_url", "") == "", mv_seen.get("backend_url"))
mtext = json.dumps(mres)
m2 = re.findall(r'\\?"(client_token|session_id)\\?"\s*:\s*\\?"([^"\\]*)', mtext)
check("MCP bodies: client_token/session_id blank", all(v == "" for _, v in m2) and m2, m2[:6])
check("MCP bodies: no bearer token", mres.get("token", "x") not in mtext.replace(mres.get("token", "x"), "", 1) if mres.get("token") else True, "")

res["parity_table"] = {k: {f: d.get(f) for f in ("client_token_len", "session_id_len", "client_ip", "backend_url", "url", "cookie_header")} for k, d in (("ws", w), ("rest", rv), ("mcp", mv_seen))}
print(json.dumps(res["parity_table"], indent=1))
print("dl frames:", res["dl_frames"][:2])
print("page_errors:", res["page_errors"], "bad:", res["bad_responses"])
print("console:", [x for x in res["console"] if x.startswith(("error", "warn"))][:8])
json.dump(res, open(f"{OUT}/parity-{L}.json", "w"), indent=1)
