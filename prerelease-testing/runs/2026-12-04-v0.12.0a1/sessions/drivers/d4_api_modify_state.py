"""D4: API routes calling app.modify_state for a browser tab's token (no cookie / with the tab's cookie / SYSTEM / webhook thread).

usage: python d4_api_modify_state.py <frontend_url> <backend_http>
"""

import sys
import time

import httpx

from qa import launch, sync_playwright, token_of, wait_text

URL, BE = sys.argv[1:3]
h = httpx.Client(trust_env=False, timeout=20)


def show(label, r):
    print(f"{label}: HTTP {r.status_code} {r.text[:400]}")


with sync_playwright() as p:
    b = launch(p)
    ctx = b.new_context()
    pg = ctx.new_page()
    pg.goto(URL)
    wait_text(pg, "#count", "0")
    time.sleep(2)
    pg.click("#inc")
    wait_text(pg, "#count", "1")
    tok = token_of(pg)
    print("token:", tok)
    show("poke default (no cookie)", h.get(f"{BE}/api/poke", params={"token": tok}))
    print("  page msg:", wait_text(pg, "#msg", None, 2))
    show("poke_raw default (no cookie)", h.get(f"{BE}/api/poke_raw", params={"token": tok}))
    show("poke system (no cookie)", h.get(f"{BE}/api/poke", params={"token": tok, "mode": "system"}))
    print("  page msg:", wait_text(pg, "#msg", "poked-system", 5))
    # same request carrying the tab's own session cookie (browser-originated fetch from the page)
    r = pg.evaluate(
        "async ([be, tok]) => { const r = await fetch(`${be}/api/poke?token=${tok}`, {credentials: 'include'}); return [r.status, await r.text()]; }",
        [BE, tok],
    )
    print(f"poke default via page fetch (with tab cookie): {r}")
    print("  page msg:", wait_text(pg, "#msg", "poked-default", 5))
    r = pg.evaluate(
        "async ([be]) => { const r = await fetch(`${be}/api/headers`, {credentials: 'include'}); return [r.status, await r.text()]; }",
        [BE],
    )
    print(f"/api/headers via page fetch (session cookie must be stripped): {r}")
    for mode in ("default", "system"):
        q = h.post(f"{BE}/api/webhook", params={"token": tok, "mode": mode}).json()
        time.sleep(1.5)
        show(f"webhook thread {mode}", h.get(f"{BE}/api/result", params={"key": q["queued"]}))
    print("  page msg:", wait_text(pg, "#msg", "webhook-system", 5))
    show("guide_example verbatim (SYSTEM)", h.get(f"{BE}/api/guide_example", params={"client_token": tok}))
    show("poke system with a made-up token", h.get(f"{BE}/api/poke", params={"token": "0" * 32 + "." + "0" * 32, "mode": "system"}))
    show("poke default with a uuid token", h.get(f"{BE}/api/poke", params={"token": "3f2b8a52-6f0e-4bd4-9a2e-111111111111"}))
    pg.click("#inc")
    print("count after API pokes + inc:", wait_text(pg, "#count", "2", 5))
    ctx.close()
    b.close()
