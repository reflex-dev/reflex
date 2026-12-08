"""Tiny TCP proxy that injects HTTP headers into the first request of every connection.

usage: python hdrproxy.py <listen_port> <target_port> <headers_json_file>
The headers file is re-read for each new connection: {"X-Forwarded-For": "1.2.3.4:5678", ...}.
Each injected request line is logged to stdout.
"""

import asyncio
import json
import sys

LP, TP, HF = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]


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
    try:
        head = await cr.readuntil(b"\r\n\r\n")
    except Exception:
        cw.close()
        return
    hdrs = json.load(open(HF))
    lines = head[:-4].split(b"\r\n")
    names = {k.lower() for k in hdrs}
    kept = [lines[0]] + [l for l in lines[1:] if l.split(b":", 1)[0].decode().strip().lower() not in names]
    for k, v in hdrs.items():
        kept.append(f"{k}: {v}".encode())
    if b"_event" in lines[0]:
        print("INJECT", lines[0].decode()[:80], hdrs, flush=True)
    sr, sw = await asyncio.open_connection("127.0.0.1", TP)
    sw.write(b"\r\n".join(kept) + b"\r\n\r\n")
    await sw.drain()
    await asyncio.gather(pipe(cr, sw), pipe(sr, cw))


async def main():
    srv = await asyncio.start_server(handle, "127.0.0.1", LP)
    async with srv:
        await srv.serve_forever()


asyncio.run(main())
