"""downstream_a2 gap 1: API tokens / MCP grants across the 0.11.0+rxe 0.9.14 -> 0.12.0a2+rxe 0.9.15 upgrade (same app dir, same Redis).

Usage (ENT_DRV=downstream_a2-mcpdrv venv, -I):
  upgrade_tokens.py <backend_base> issue   -> anonymous REST token: bump(5) + retrieve_state; anonymous MCP token: bump(7); saves tokens
  upgrade_tokens.py <backend_base> probe   -> replays the saved anonymous REST + MCP tokens and the OAuth tokens of mcp_oauth_a2.py
                                              label "upg" (access: REST retrieve_state + MCP whoami; refresh: token endpoint), then
                                              checks a freshly granted token works.
Writes logs/upgrade-tokens-<phase>.json under the fixture work dir.
"""

import asyncio
import json
import sys

import httpx

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from common import W, save  # noqa: E402
from mcp_common import AGENT, call, mcp_session, read  # noqa: E402

BASE, PHASE = sys.argv[1].rstrip("/"), sys.argv[2]
MCP = BASE + "/_reflex/mcp/"
REST = BASE + "/_reflex/event/entauth___entauth____agent_state/"
SAVED = W / "run" / "upgrade-anon-tokens.json"
OAUTH = W / "run" / "oauth-tokens-upg.json"
ev = {"phase": PHASE}


def resp(r):
    return {"status": r.status_code, "www": r.headers.get("www-authenticate"), "body": r.text[:400]}


async def mcp_bump(token, amount):
    try:
        async with mcp_session(MCP, token) as s:
            names = (await call(s, "search_events", {"query": "bump"}))["value"]["results"]
            nm = next(e["name"] for e in names if e["name"].endswith("agent_state.bump"))
            out = await call(s, "queue_event", {"event_name": nm, "payload": {"amount": amount}})
            return {"bump": {"is_error": out["is_error"], "value": str(out["value"])[:200]},
                    "count": await read(s, f"reflex://state/vars/{AGENT}/count")}
    except BaseException as exc:  # noqa: BLE001 - record whatever the transport raised (ExceptionGroup included)
        return {"exception": f"{type(exc).__name__}: {str(exc)[:400]}"}


def raw_mcp_init(c, token):
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "upg", "version": "1"}}}
    return resp(c.post(MCP, json=init, headers={"Accept": "application/json, text/event-stream", "Authorization": "Bearer " + token}))


with httpx.Client(timeout=60, trust_env=False) as c:
    if PHASE == "issue":
        g = c.post(BASE + "/_reflex/auth/token").json()
        h = {"Authorization": "Bearer " + g["access_token"]}
        ev["rest_bump"] = resp(c.post(REST + "bump", json={"amount": 5}, headers=h))
        st = c.post(BASE + "/_reflex/retrieve_state", json={}, headers=h)
        ev["rest_retrieve"] = {"status": st.status_code, "count": st.json().get(AGENT, {}).get("count")}
        g2 = c.post(BASE + "/_reflex/auth/token").json()
        ev["mcp"] = asyncio.run(mcp_bump(g2["access_token"], 7))
        SAVED.write_text(json.dumps({"rest": g, "mcp": g2}))
    else:
        saved = json.loads(SAVED.read_text())
        rest_tok, mcp_tok = saved["rest"]["access_token"], saved["mcp"]["access_token"]
        h = {"Authorization": "Bearer " + rest_tok}
        ev["old_rest_retrieve"] = resp(c.post(BASE + "/_reflex/retrieve_state", json={}, headers=h))
        ev["old_rest_bump"] = resp(c.post(REST + "bump", json={"amount": 1}, headers=h))
        ev["old_mcp_raw_init"] = raw_mcp_init(c, mcp_tok)
        ev["old_mcp_sdk"] = asyncio.run(mcp_bump(mcp_tok, 1))
        if OAUTH.exists():
            o = json.loads(OAUTH.read_text())
            ev["old_oauth_retrieve"] = resp(c.post(BASE + "/_reflex/retrieve_state", json={}, headers={"Authorization": "Bearer " + o["access_token"]}))
            ev["old_oauth_mcp_raw_init"] = raw_mcp_init(c, o["access_token"])
            md = c.get(BASE + "/.well-known/oauth-authorization-server")
            ev["as_metadata"] = md.status_code
            client = json.loads((W / "run" / "oauth-client-upg.json").read_text()) if (W / "run" / "oauth-client-upg.json").exists() else None
            if client and md.status_code == 200:
                ev["old_refresh"] = resp(c.post(md.json()["token_endpoint"], data={
                    "grant_type": "refresh_token", "refresh_token": o["refresh_token"], "client_id": client["client_id"],
                    "client_secret": client["client_secret"], "resource": BASE + "/_reflex/mcp"}))
        g = c.post(BASE + "/_reflex/auth/token")
        ev["new_grant"] = {"status": g.status_code}
        nh = {"Authorization": "Bearer " + g.json()["access_token"]}
        ev["new_rest_bump"] = resp(c.post(REST + "bump", json={"amount": 2}, headers=nh))
        st = c.post(BASE + "/_reflex/retrieve_state", json={}, headers=nh)
        ev["new_rest_retrieve"] = {"status": st.status_code, "count": st.json().get(AGENT, {}).get("count")}
        ev["new_mcp"] = asyncio.run(mcp_bump(c.post(BASE + "/_reflex/auth/token").json()["access_token"], 3))
save(f"upgrade-tokens-{PHASE}.json", ev)
print(json.dumps(ev, default=str, indent=1)[:8000])
