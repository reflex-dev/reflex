"""Verifier probe for E-1: replay the ModelWrapper data request from the page with default vs 'include' credentials,
then reload /model with window.fetch patched to send credentials:'include' for the backend origin and count rows.
Usage: driver/bin/python -I probe_credentials.py <frontend_url> <label> <out_json>"""
import json, sys, time
from playwright.sync_api import sync_playwright

assert "/envs/driver/" in sys.executable, sys.executable
U, L, OUT = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
res = {"label": L}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context()
    pg = ctx.new_page()
    reqs = []
    pg.on("request", lambda r: reqs.append(r) if "abstract-wrapper-data" in r.url else None)
    pg.goto(U + "/model")
    pg.wait_for_selector(".ag-header-cell-text", timeout=60000)
    time.sleep(5)
    r0 = reqs[0]
    hdrs = r0.headers
    res["first_request"] = {"url": r0.url, "has_cookie_header": "cookie" in hdrs,
                            "has_client_token_header": "x-reflex-client-token" in hdrs}
    tok = hdrs["x-reflex-client-token"]
    res["replay"] = pg.evaluate("""async ([url, tok]) => {
        const out = {};
        for (const cred of ['same-origin', 'include']) {
            const r = await fetch(url, {headers: {'X-Reflex-Client-Token': tok}, credentials: cred});
            const t = await r.text();
            out[cred] = {status: r.status, body: t.slice(0, 160)};
        }
        return out;
    }""", [r0.url, tok])
    res["cookies"] = [{k: c[k] for k in ("name", "domain", "httpOnly", "sameSite")} for c in ctx.cookies()]
    # second context: patch window.fetch so cross-origin backend fetches include credentials (the candidate rxe fix)
    ctx2 = b.new_context()
    ctx2.add_init_script("""(() => { const f = window.fetch; window.fetch = (u, o) => {
        o = o || {}; if (String(u).includes('abstract-wrapper-data')) o = {...o, credentials: 'include'}; return f(u, o); }; })();""")
    pg2 = ctx2.new_page()
    st = []
    pg2.on("response", lambda r: st.append(r.status) if "abstract-wrapper-data" in r.url else None)
    for route in ("/model", "/ssrm"):
        st.clear()
        pg2.goto(U + route)
        pg2.wait_for_selector(".ag-header-cell-text", timeout=60000)
        time.sleep(6)
        names = [t for t in pg2.locator(".ag-row .ag-cell[col-id='name']").all_inner_texts() if t.strip()]
        res[f"patched_fetch{route}"] = {"statuses": st[:], "rows": len(names), "first": names[:3]}
    b.close()
json.dump(res, open(OUT, "w"), indent=1)
print(json.dumps(res, indent=1))
