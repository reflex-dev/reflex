"""Tiny aiohttp reverse proxy (venv $SB/envs/sessions-sio) that forwards HTTP + websockets but NOT /_reflex/session.

usage: python proxy_nosession.py <listen_port> <upstream e.g. http://localhost:3142> [block_status=405|pass]
Logs each request line to stdout.
"""

import asyncio
import sys

import aiohttp
from aiohttp import web

PORT, UP = int(sys.argv[1]), sys.argv[2].rstrip("/")
BLOCK = sys.argv[3] if len(sys.argv) > 3 else "405"
HOP = {"connection", "keep-alive", "transfer-encoding", "upgrade", "content-length", "sec-websocket-key",
       "sec-websocket-version", "sec-websocket-extensions", "sec-websocket-protocol", "content-encoding"}


async def handler(request: web.Request):
    path_qs = request.rel_url.path_qs
    print(f"{request.method} {path_qs}", flush=True)
    if request.path.startswith("/_reflex/session") and BLOCK != "pass":
        return web.Response(status=int(BLOCK), text="blocked by proxy")
    headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP}
    sess: aiohttp.ClientSession = request.app["client"]
    if request.headers.get("upgrade", "").lower() == "websocket":
        protos = [p.strip() for p in request.headers.get("sec-websocket-protocol", "").split(",") if p.strip()]
        ws_server = web.WebSocketResponse(protocols=protos)
        await ws_server.prepare(request)
        async with sess.ws_connect(UP + path_qs, headers=headers, protocols=protos) as ws_client:
            async def c2s():
                async for m in ws_server:
                    if m.type == aiohttp.WSMsgType.TEXT:
                        await ws_client.send_str(m.data)
                    elif m.type == aiohttp.WSMsgType.BINARY:
                        await ws_client.send_bytes(m.data)
                    else:
                        break
                await ws_client.close()

            async def s2c():
                async for m in ws_client:
                    if m.type == aiohttp.WSMsgType.TEXT:
                        await ws_server.send_str(m.data)
                    elif m.type == aiohttp.WSMsgType.BINARY:
                        await ws_server.send_bytes(m.data)
                    else:
                        break
                await ws_server.close()

            await asyncio.gather(c2s(), s2c(), return_exceptions=True)
        return ws_server
    body = await request.read()
    async with sess.request(request.method, UP + path_qs, headers=headers, data=body, allow_redirects=False) as r:
        data = await r.read()
        out = web.Response(status=r.status, body=data)
        for k, v in r.headers.items():
            if k.lower() not in HOP:
                out.headers.add(k, v)
        return out


async def main():
    app = web.Application()
    app["client"] = aiohttp.ClientSession()
    app.router.add_route("*", "/{tail:.*}", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", PORT).start()
    print(f"proxy :{PORT} -> {UP} block={BLOCK}", flush=True)
    await asyncio.Event().wait()


asyncio.run(main())
