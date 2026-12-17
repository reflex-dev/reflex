"""MCP half of drive_parity.py: anonymous token, queue_event probe(tag=mcp), read seen + root state. Prints one JSON line."""
import asyncio, json, sys
import reflex
assert f"/envs/{sys.argv[3]}/" in reflex.__file__, reflex.__file__
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
B, STATE = sys.argv[1], sys.argv[2]
def tv(r):
    t = "\n".join(c.text for c in (r.contents if hasattr(r, "contents") else r.content) if hasattr(c, "text"))
    try: return json.loads(t)
    except Exception: return t
async def main():
    out = {}
    async with httpx.AsyncClient(trust_env=False) as c:
        tok = (await c.post(B + "/_reflex/auth/token")).json()["access_token"]
    out["token"] = tok
    async with httpx.AsyncClient(trust_env=False, headers={"Authorization": "Bearer " + tok, "Cookie": "probe_cookie=SHOULD_NOT_LEAK"}) as c:
        async with streamable_http_client(B + __import__("os").environ.get("MCP_PATH", "/_reflex/mcp"), http_client=c) as (r, w, _):
            async with ClientSession(r, w) as s:
                await s.initialize()
                out["tools"] = [t.name for t in (await s.list_tools()).tools]
                ev = tv(await s.call_tool("search_events", {"query": "probe"}))
                events = ev if isinstance(ev, list) else ev.get("results", [])
                name = next(e["name"] for e in events if e["name"].endswith(".probe"))
                out["event_name"] = name
                out["queue"] = tv(await s.call_tool("queue_event", {"event_name": name, "payload": {"tag": "mcp"}}))
                seen = tv(await s.read_resource(f"reflex://state/vars/{STATE}/seen"))
                out["seen_raw"] = seen
                out["seen"] = seen.get("value") if isinstance(seen, dict) else seen
                out["root"] = tv(await s.read_resource("reflex://state/vars/reflex___state____state"))
    print(json.dumps(out, default=str))
asyncio.run(main())
