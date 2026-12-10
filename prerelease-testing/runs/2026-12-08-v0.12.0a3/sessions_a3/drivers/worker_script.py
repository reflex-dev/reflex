"""#8156: a worker process (not the server) imports the app and calls app.modify_state on Redis.

usage (cwd = the app dir, same REFLEX_REDIS_URL / REFLEX_SECRET_KEY as the server):
  <venv>/bin/python worker_script.py <backend base url>
"""
import asyncio
import json
import os
import sys
import urllib.request

import reflex as rx

assert os.environ.get("QA_VENV", "/qa/envs/") in rx.__file__, rx.__file__
from importlib.metadata import version

print("worker reflex", version("reflex"), "redis", os.environ.get("REFLEX_REDIS_URL"))
B = sys.argv[1]
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http(path, data=None, cookie=None, origin=None):
    req = urllib.request.Request(B + path, data=data, method="POST" if data is not None else "GET")
    req.add_header("Content-Type", "application/json")
    if cookie:
        req.add_header("Cookie", cookie)
    if origin:
        req.add_header("Origin", origin)
    with opener.open(req, timeout=10) as r:
        return r.headers.get_all("Set-Cookie") or [], r.read().decode()


setc, body = http("/_reflex/session", b"{}")
T = json.loads(body)["client_token"]
cookie = next(c.split(";")[0] for c in setc if c.startswith("__Host-"))
print("client token", T[:12], "cookie", cookie.split("=")[0])
sys.path.insert(0, os.getcwd())
from sessapp.sessapp import S, app  # noqa: E402

try:
    from reflex_base.session import SessionToken
except ImportError:
    SessionToken = None


async def attempt(label, **kw):
    try:
        async with app.modify_state(rx.BaseStateToken(ident=T, cls=S), **kw) as root:
            st = await root.get_state(S)
            st.count = {"none": 11, "system": 42, "owner": 77, "other": 99}[label]
        print(f"{label}: OK")
    except Exception as e:  # noqa: BLE001
        print(f"{label}: {type(e).__module__}.{type(e).__name__}: {e}")


async def main():
    await attempt("none")
    if SessionToken is not None:
        await attempt("system", session_token=SessionToken.SYSTEM)
        mgr = app._session_token_manager
        owner = mgr.decode(cookie.split("=", 1)[1])
        print("decoded owner session:", None if owner is None else owner.id[:12])
        await attempt("owner", session_token=owner)
        await attempt("other", session_token=mgr.create())
    print("server sees (poke with owner cookie):", http(f"/api/poke?token={T}", cookie=cookie)[1])


asyncio.run(main())
