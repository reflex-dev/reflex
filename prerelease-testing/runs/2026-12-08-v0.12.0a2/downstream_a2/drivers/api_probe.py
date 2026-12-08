"""EventHandlerAPIPlugin REST probe: token grant, event call, state read, leak scan.
Usage: driver/bin/python -I api_probe.py <backend_base_url> <label>  -> out/api-<label>.json"""
import json, re, sys
import httpx

assert "/envs/driver/" in sys.executable, sys.executable
B, L = sys.argv[1].rstrip("/"), sys.argv[2]
out = {"label": L, "steps": []}
c = httpx.Client(base_url=B, timeout=20, trust_env=False)

def rec(name, r):
    body = r.text
    leak = sorted(set(re.findall(r'"(client_token|session_id|token|rx_router_session[^"]*|session)"\s*:', body)))
    out["steps"].append({"name": name, "status": r.status_code, "ctype": r.headers.get("content-type"),
                         "set_cookie": r.headers.get_list("set-cookie"), "leak_keys": leak, "body": body[:600]})
    print(f"{name}: {r.status_code} leak_keys={leak} set-cookie={r.headers.get_list('set-cookie')} body={body[:260]!r}")
    return r

rec("openapi", c.get("/_reflex/events/openapi.yaml"))
rec("catalog", c.get("/.well-known/api-catalog"))
rec("no-bearer bump", c.post("/_reflex/event/entgrid___entgrid____grid_state/bump", json={"amount": 2}))
rec("bad-bearer bump", c.post("/_reflex/event/entgrid___entgrid____grid_state/bump", json={"amount": 2}, headers={"Authorization": "Bearer nope"}))
t = rec("token grant", c.post("/_reflex/auth/token"))
tok = t.json().get("access_token") if t.status_code == 200 else None
h = {"Authorization": f"Bearer {tok}"}
paths = []
if tok:
    rec("bump amount=2", c.post("/_reflex/event/entgrid___entgrid____grid_state/bump", json={"amount": 2}, headers=h))
    rec("bump again", c.post("/_reflex/event/entgrid___entgrid____grid_state/bump", json={"amount": 3}, headers=h))
    rec("set_note", c.post("/_reflex/event/entgrid___entgrid____grid_state/set_note", json={"value": "from-rest"}, headers=h))
    rec("ticker (bg)", c.post("/_reflex/event/entgrid___entgrid____grid_state/ticker", json={}, headers=h))
    import time; time.sleep(2.5)
    for p in ("/_reflex/state", "/_reflex/events/state", "/_reflex/retrieve_state", "/_reflex/event/state"):
        r = c.get(p, headers=h)
        if r.status_code != 404:
            rec(f"GET {p}", r)
        r = c.post(p, headers=h, json={})
        if r.status_code not in (404, 405):
            rec(f"POST {p}", r)
    rec("bad arg type", c.post("/_reflex/event/entgrid___entgrid____grid_state/bump", json={"amount": "x"}, headers=h))
    rec("malformed json", c.post("/_reflex/event/entgrid___entgrid____grid_state/bump", content=b"{", headers={**h, "content-type": "application/json"}))
json.dump(out, open(__import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "..", "out", f"api-{L}.json"), "w"), indent=1)
# leak scan of every recorded body for a non-empty client_token/session_id value
bad = [s["name"] for s in out["steps"] if re.search(r'"(client_token|session_id)"\s*:\s*"[^"]+', s["body"])]
print("[PASS]" if not bad else "[FAIL]", "no non-empty client_token/session_id in REST bodies", bad)
