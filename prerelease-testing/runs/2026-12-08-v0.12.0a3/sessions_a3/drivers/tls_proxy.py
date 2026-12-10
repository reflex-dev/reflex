"""Minimal TLS-terminating reverse proxy for QA: https://0.0.0.0:<listen> -> http://127.0.0.1:<upstream>.

Appends `X-Forwarded-Proto: https` and `X-Forwarded-For: <peer>` to each request head (like nginx's
proxy_add_x_forwarded_for), forces `Connection: close` on non-upgrade requests so every request gets its own
connection (and its own injected headers), and pipes bytes both ways (WebSocket upgrades included).
usage: python tls_proxy.py <listen port> <upstream port> <cert.pem> <key.pem>
"""
import asyncio
import ssl
import sys

LISTEN, UP, CERT, KEY = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4]


async def pipe(r, w):
    try:
        while data := await r.read(65536):
            w.write(data)
            await w.drain()
    except Exception:
        pass
    finally:
        try:
            w.close()
        except Exception:
            pass


async def handle(cr, cw):
    peer = cw.get_extra_info("peername")[0]
    try:
        head = await cr.readuntil(b"\r\n\r\n")
    except Exception:
        cw.close()
        return
    lines = head[:-4].split(b"\r\n")
    upgrade = any(l.lower().startswith(b"upgrade:") for l in lines[1:])
    out = [lines[0]]
    xff = None
    xfp = None
    for l in lines[1:]:
        k = l.split(b":", 1)[0].strip().lower()
        if k == b"connection" and not upgrade:
            continue
        if k == b"x-forwarded-for":
            xff = l.split(b":", 1)[1].strip()
            continue
        if k == b"x-forwarded-proto":
            xfp = l.split(b":", 1)[1].strip()
            continue
        out.append(l)
    out.append(b"X-Forwarded-For: " + ((xff + b", ") if xff else b"") + peer.encode())
    out.append(b"X-Forwarded-Proto: " + ((xfp + b", ") if xfp else b"") + b"https")
    if not upgrade:
        out.append(b"Connection: close")
    ur, uw = await asyncio.open_connection("127.0.0.1", UP)
    uw.write(b"\r\n".join(out) + b"\r\n\r\n")
    await uw.drain()
    await asyncio.gather(pipe(cr, uw), pipe(ur, cw))


async def main():
    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.load_cert_chain(CERT, KEY)
    srv = await asyncio.start_server(handle, "0.0.0.0", LISTEN, ssl=ctx)
    print(f"tls proxy :{LISTEN} -> 127.0.0.1:{UP}", flush=True)
    async with srv:
        await srv.serve_forever()


asyncio.run(main())
