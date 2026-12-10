"""Round-robin reverse proxy for QA (aiohttp): serves an exported static frontend and spreads backend
routes over N upstream backends. Websocket upgrades are proxied (one upstream per socket).

usage: python rr_proxy.py --port P --static DIR --up http://127.0.0.1:8462 --up http://127.0.0.1:8463
         [--tls CERT KEY] [--no-session 405] [--frame-parent ORIGIN]
Backend routes: /_event, /_reflex/session, /_upload, /ping, /_health, /_all_routes, /api/*.
Every proxied request is logged as one line: `<t> <method> <path> -> <upstream> <status>`.
Keeps the client's Host header (the prod websocket origin check compares Origin with Host) and appends
X-Forwarded-For / X-Forwarded-Proto like nginx.
"""

import argparse
import asyncio
import itertools
import random
import mimetypes
import ssl
import sys
import time
from pathlib import Path

import aiohttp
from aiohttp import web

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, required=True)
ap.add_argument("--host", default="0.0.0.0")
ap.add_argument("--static", default=None)
ap.add_argument("--up", action="append", required=True)
ap.add_argument("--tls", nargs=2, default=None)
ap.add_argument("--no-session", type=int, default=0, help="answer /_reflex/session with this status")
ap.add_argument("--random", action="store_true", help="pick upstream uniformly at random (verifier)")
ap.add_argument("--failover", action="store_true", help="on an upstream connect error try the next upstream (like nginx proxy_next_upstream error)")
ap.add_argument("--no-xfp", action="store_true", help="do not add X-Forwarded-Proto")
args = ap.parse_args()

BACKEND_PREFIXES = ("/_event", "/_reflex/", "/_upload", "/ping", "/_health", "/_all_routes", "/api/")
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
       "transfer-encoding", "upgrade", "content-length", "host"}
RR = itertools.cycle(args.up)
T0 = time.time()
STATIC = Path(args.static) if args.static else None
SCHEME = "https" if args.tls else "http"


def log(*a):
    print(f"{time.time() - T0:7.2f}", *a, flush=True)


def fwd_headers(request):
    h = {k: v for k, v in request.headers.items() if k.lower() not in HOP}
    h["Host"] = request.headers.get("Host", "")
    peer = request.remote or ""
    xff = request.headers.get("X-Forwarded-For")
    h["X-Forwarded-For"] = f"{xff}, {peer}" if xff else peer
    if not args.no_xfp:
        h["X-Forwarded-Proto"] = SCHEME
    return h


async def proxy_ws(request, up):
    h = fwd_headers(request)
    protos = [p.strip() for p in request.headers.get("Sec-WebSocket-Protocol", "").split(",") if p.strip()]
    for k in list(h):
        if k.lower().startswith("sec-websocket"):
            h.pop(k)
    url = up.replace("http", "ws", 1) + request.path_qs
    sess = request.app["client"]
    try:
        ws_u = await sess.ws_connect(url, headers=h, autoping=False, max_msg_size=0, protocols=protos)
    except aiohttp.WSServerHandshakeError as e:
        log("WS", request.path, "->", up, "handshake", e.status)
        return web.Response(status=e.status or 502, text="upstream websocket handshake failed")
    ws_c = web.WebSocketResponse(autoping=False, max_msg_size=0, protocols=[ws_u.protocol] if ws_u.protocol else ())
    await ws_c.prepare(request)
    log("WS", request.path, "->", up, "open")

    async def c2u():
        async for m in ws_c:
            if m.type == aiohttp.WSMsgType.TEXT:
                await ws_u.send_str(m.data)
            elif m.type == aiohttp.WSMsgType.BINARY:
                await ws_u.send_bytes(m.data)
            elif m.type == aiohttp.WSMsgType.PING:
                await ws_u.ping(m.data)
            elif m.type == aiohttp.WSMsgType.PONG:
                await ws_u.pong(m.data)
        await ws_u.close()

    async def u2c():
        async for m in ws_u:
            if m.type == aiohttp.WSMsgType.TEXT:
                await ws_c.send_str(m.data)
            elif m.type == aiohttp.WSMsgType.BINARY:
                await ws_c.send_bytes(m.data)
            elif m.type == aiohttp.WSMsgType.PING:
                await ws_c.ping(m.data)
            elif m.type == aiohttp.WSMsgType.PONG:
                await ws_c.pong(m.data)
        await ws_c.close()

    await asyncio.gather(c2u(), u2c(), return_exceptions=True)
    log("WS", request.path, "->", up, "closed")
    return ws_c


async def handler(request):
    path = request.path
    if path.startswith(BACKEND_PREFIXES) or STATIC is None:  # no --static: proxy every path
        if args.no_session and path.startswith("/_reflex/session"):
            log(request.method, path, "-> (blocked)", args.no_session)
            return web.Response(status=args.no_session, text="blocked by proxy")
        is_ws = request.headers.get("Upgrade", "").lower() == "websocket"
        body = b"" if is_ws else await request.read()
        sess = request.app["client"]
        tries = len(args.up) if args.failover else 1
        tried = set()
        for attempt in range(tries):
            up = random.choice(args.up) if args.random else next(RR)
            while up in tried:  # concurrent requests share the cycle: never retry the same upstream
                up = next(RR) if not args.random else random.choice(args.up)
            tried.add(up)
            if is_ws:
                try:
                    return await proxy_ws(request, up)
                except aiohttp.ClientConnectorError as e:
                    log("WS", request.path, "->", up, "connect-error", type(e).__name__)
                    if attempt == tries - 1:
                        return web.Response(status=502, text="upstream down")
                    continue
            try:
                r_cm = sess.request(request.method, up + request.path_qs, headers=fwd_headers(request), data=body,
                                    allow_redirects=False)
                r = await r_cm.__aenter__()
                break
            except aiohttp.ClientConnectorError as e:
                log(request.method, path, "->", up, "connect-error", type(e).__name__)
                if attempt == tries - 1:
                    return web.Response(status=502, text="upstream down")
        try:
            data = await r.read()
            resp = web.Response(status=r.status, body=data)
            for k, v in r.headers.items():
                if k.lower() not in HOP and k.lower() != "content-encoding":
                    resp.headers.add(k, v)
            if "Content-Encoding" in r.headers:
                resp.headers["Content-Encoding"] = r.headers["Content-Encoding"]
            sc = [v.split(";")[0].split("=")[0] for v in r.headers.getall("Set-Cookie", [])]
            log(request.method, path, "->", up, r.status, ("set-cookie " + ",".join(sc)) if sc else "")
            return resp
        finally:
            await r_cm.__aexit__(None, None, None)
    if STATIC is None:
        return web.Response(status=404)
    rel = path.lstrip("/")
    cands = [STATIC / rel, STATIC / rel / "index.html", STATIC / (rel + ".html")]
    for c in cands:
        if c.is_file() and STATIC.resolve() in c.resolve().parents:
            ct = mimetypes.guess_type(str(c))[0] or "application/octet-stream"
            if c.suffix == ".js":
                ct = "text/javascript"
            return web.Response(body=c.read_bytes(), content_type=ct)
    fb = STATIC / "404.html"
    if fb.is_file():
        return web.Response(status=404, body=fb.read_bytes(), content_type="text/html")
    return web.Response(status=404)


async def on_startup(app):
    app["client"] = aiohttp.ClientSession(auto_decompress=False, cookie_jar=aiohttp.DummyCookieJar())


async def on_cleanup(app):
    await app["client"].close()


app = web.Application(client_max_size=64 * 1024 * 1024)
app.router.add_route("*", "/{tail:.*}", handler)
app.on_startup.append(on_startup)
app.on_cleanup.append(on_cleanup)
ssl_ctx = None
if args.tls:
    ssl_ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ssl_ctx.load_cert_chain(*args.tls)
log(f"rr_proxy {SCHEME}://{args.host}:{args.port} static={STATIC} ups={args.up} no_session={args.no_session}")
web.run_app(app, host=args.host, port=args.port, ssl_context=ssl_ctx, print=None, access_log=None)
