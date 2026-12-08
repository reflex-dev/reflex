"""REST round trip: token -> bump(2) -> set_note -> ticker (bg) -> wait -> retrieve_state; print the GridState values and
the full streamed body of the bg handler. Usage: driver/bin/python -I api_roundtrip.py <backend_base_url>"""
import json, sys, time
import httpx

assert "/envs/driver/" in sys.executable, sys.executable
c = httpx.Client(base_url=sys.argv[1].rstrip("/"), timeout=30, trust_env=False)
tok = c.post("/_reflex/auth/token").json()["access_token"]
h = {"Authorization": f"Bearer {tok}"}
S = "/_reflex/event/entgrid___entgrid____grid_state/"
print("bump", c.post(S + "bump", json={"amount": 2}, headers=h).status_code)
print("set_note", c.post(S + "set_note", json={"value": "from-rest"}, headers=h).status_code)
r = c.post(S + "ticker", json={}, headers=h)
lines = [l for l in r.text.splitlines() if l.strip()]
print("ticker", r.status_code, r.headers.get("content-type"), "lines:", len(lines))
for l in lines:
    d = json.loads(l); g = d.get("reflex___state____state.entgrid___entgrid____grid_state")
    print("  ticker line grid_state:", g)
time.sleep(3)
st = c.post("/_reflex/retrieve_state", json={}, headers=h).json()
print("retrieve_state grid:", {k: v for k, v in st.get("reflex___state____state.entgrid___entgrid____grid_state", {}).items() if k in ("counter", "note", "bg_ticks")})
