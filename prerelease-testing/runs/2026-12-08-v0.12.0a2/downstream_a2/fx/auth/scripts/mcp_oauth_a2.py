"""downstream_a2: MCP OAuth end to end on entauth (+ EventHandlerAPIPlugin), and the REST retrieve_state preflight.

Usage (ENT_DRV=downstream_a2-mcpdrv, run with that venv's python -I):
  mcp_oauth_a2.py <backend_base> <label> flow       -> OAuth (alice, approve all scopes), MCP tools/read/write/upload,
                                                      REST event + retrieve_state with the OAuth bearer; saves tokens
  mcp_oauth_a2.py <backend_base> <label> retrieve   -> POST /_reflex/retrieve_state with the saved OAuth bearer (status + body)
  mcp_oauth_a2.py <backend_base> <label> whoami     -> MCP queue_event whoami with the saved bearer
Writes logs/mcp-oauth-a2-<label>-<phase>.json under the fixture work dir.
"""

import asyncio
import json
import re
import sys
from urllib.parse import parse_qs, urlencode, urlparse

import httpx
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from common import CHROMIUM, W, attach, login, save  # noqa: E402
from mcp_common import AGENT, call, mcp_session, pkce, read  # noqa: E402

BASE, LABEL, PHASE = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
RESOURCE = BASE + "/_reflex/mcp"
MCP = BASE + "/_reflex/mcp/"
CALLBACK = "http://localhost:8638/mcp-return"
TOKFILE = W / "run" / f"oauth-tokens-{LABEL}.json"
REST_STATE = "/_reflex/event/entauth___entauth____agent_state/"
ev = {"label": LABEL, "phase": PHASE}


def oauth_tokens(client):
    md = client.get(BASE + "/.well-known/oauth-authorization-server").json()
    reg = client.post(md["registration_endpoint"], json={
        "client_name": "downstream_a2 agent", "redirect_uris": [CALLBACK],
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
        "token_endpoint_auth_method": "client_secret_post", "scope": "profile:read items:write"})
    ev["register"] = reg.status_code
    reg = reg.json()
    (W / "run" / f"oauth-client-{LABEL}.json").write_text(json.dumps({k: reg[k] for k in ("client_id", "client_secret")}))
    verifier, challenge = pkce()
    url = md["authorization_endpoint"] + "?" + urlencode({
        "client_id": reg["client_id"], "redirect_uri": CALLBACK, "response_type": "code",
        "code_challenge": challenge, "code_challenge_method": "S256", "state": "st-a2",
        "resource": RESOURCE, "scope": "profile:read items:write"})
    sink = {}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROMIUM)
        ctx = b.new_context()
        ctx.route(CALLBACK + "**", lambda r: r.fulfill(status=200, content_type="text/html", body="<p>cb</p>"))
        page = ctx.new_page()
        attach(page, sink)
        page.set_default_timeout(45_000)
        page.goto(url)
        page.get_by_role("button", name="Login with Generic").click()
        page.wait_for_url(re.compile("/oauth2/authorize"))
        page.locator('button[name="sub"][value="alice"]').click()
        page.wait_for_url(re.compile("/agent-consent"))
        expect(page.get_by_role("button", name="Approve", exact=True)).to_be_enabled()
        page.screenshot(path=str(W / "screenshots" / f"a2-{LABEL}-consent.png"))
        page.get_by_role("button", name="Approve", exact=True).click()
        page.wait_for_url(lambda u: u.startswith(CALLBACK))
        code = parse_qs(urlparse(page.url).query)["code"][0]
        b.close()
    ev["browser"] = {"page_errors": sink["page_errors"], "http_errors": sink["http_errors"],
                     "console_errors": [c for c in sink["console"] if c["type"] == "error"][:8]}
    tok = client.post(md["token_endpoint"], data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": CALLBACK,
        "client_id": reg["client_id"], "client_secret": reg["client_secret"],
        "code_verifier": verifier, "resource": RESOURCE})
    ev["exchange"] = tok.status_code
    t = tok.json()
    ev["granted_scope"] = t.get("scope")
    return t


async def mcp_flow(token):
    out = {}
    async with mcp_session(MCP, token) as s:
        out["tools"] = [t.name for t in (await s.list_tools()).tools]
        names = (await call(s, "search_events", {"query": ""}))["value"]["results"]
        n = {e["name"].rsplit(".", 1)[-1]: e["name"] for e in names if "agent_state" in e["name"]}
        out["whoami"] = await call(s, "queue_event", {"event_name": n["whoami"]})  # protected write (reads identity)
        out["whoami_result"] = await read(s, f"reflex://state/vars/{AGENT}/whoami_result")  # state read
        out["bump"] = await call(s, "queue_event", {"event_name": n["bump"], "payload": {"amount": 3}})
        out["scoped_write"] = await call(s, "queue_event", {"event_name": n["scoped_write"]})
        out["scoped_writes"] = await read(s, f"reflex://state/vars/{AGENT}/scoped_writes")
        out["private_summary"] = await read(s, "state-resource://entauth___entauth____agent_state/private_summary")
        up = await call(s, "queue_event", {"event_name": n["handle_upload"], "payload": {}})
        out["upload_directions"] = up if up["is_error"] else {"status": up["value"].get("status")}
        spec = None if up["is_error"] else up["value"].get("upload")
        if spec:
            async with httpx.AsyncClient(timeout=30, trust_env=False) as c:
                field = spec["form_fields"][0]["name"]
                r = await c.post(spec["url"], files=[(field, ("oauth.txt", b"oauth-up", "text/plain"))], headers=spec.get("headers") or {})
                out["upload_post"] = {"status": r.status_code, "body": r.text[:300]}
        out["uploaded"] = await read(s, f"reflex://state/vars/{AGENT}/uploaded")
    return out


def rest(client, token):
    h = {"Authorization": "Bearer " + token}
    out = {}
    r = client.post(BASE + REST_STATE + "bump", json={"amount": 10}, headers=h)
    out["rest_bump"] = {"status": r.status_code, "body": r.text[:300]}
    r = client.post(BASE + REST_STATE + "whoami", json={}, headers=h)
    out["rest_whoami"] = {"status": r.status_code, "body": r.text[:300]}
    out["retrieve_state"] = retrieve(client, token)
    return out


def retrieve(client, token):
    r = client.post(BASE + "/_reflex/retrieve_state", json={}, headers={"Authorization": "Bearer " + token})
    body = r.text
    try:
        j = r.json()
        agent = j.get(AGENT, {}) if isinstance(j, dict) else {}
        auth = {k: v for k, v in j.items() if "auth_user" in k} if isinstance(j, dict) else {}
        summary = {"agent": {k: agent.get(k) for k in ("count", "whoami_result", "uploaded", "scoped_writes", "private_note")},
                   "auth_user_states": json.dumps(auth)[:600], "error": j.get("error") if isinstance(j, dict) else None}
    except Exception:
        summary = {"raw": body[:300]}
    return {"status": r.status_code, **summary}


with httpx.Client(timeout=60, trust_env=False) as client:
    if PHASE == "flow":
        t = oauth_tokens(client)
        TOKFILE.write_text(json.dumps(t))
        ev["mcp"] = asyncio.run(mcp_flow(t["access_token"]))
        ev["rest"] = rest(client, t["access_token"])
    else:
        t = json.loads(TOKFILE.read_text())
        if PHASE == "retrieve":
            ev["retrieve_state"] = retrieve(client, t["access_token"])
        elif PHASE == "whoami":
            async def who():
                async with mcp_session(MCP, t["access_token"]) as s:
                    names = (await call(s, "search_events", {"query": "whoami"}))["value"]["results"]
                    nm = next(e["name"] for e in names if e["name"].endswith("agent_state.whoami"))
                    return await call(s, "queue_event", {"event_name": nm})
            try:
                ev["whoami"] = asyncio.run(who())
            except Exception as exc:
                ev["whoami"] = {"exception": f"{type(exc).__name__}: {str(exc)[:400]}"}
save(f"mcp-oauth-a2-{LABEL}-{PHASE}.json", ev)
print(json.dumps(ev, default=str)[:6000])
