"""TCP proxy: listen LPORT -> 127.0.0.1:TPORT. Control via file: write 'drop' to kill all conns, 'block'/'unblock' to refuse new."""
import asyncio, sys, os
LPORT, TPORT = int(sys.argv[1]), int(sys.argv[2])
CTL = sys.argv[3]
conns = set(); blocked = False
async def pipe(r, w):
    try:
        while (d := await r.read(65536)):
            w.write(d); await w.drain()
    except Exception: pass
    finally:
        try: w.close()
        except Exception: pass
async def handle(r, w):
    if blocked:
        w.close(); return
    try:
        tr, tw = await asyncio.open_connection("127.0.0.1", TPORT)
    except Exception:
        w.close(); return
    conns.add(w); conns.add(tw)
    await asyncio.gather(pipe(r, tw), pipe(tr, w))
    conns.discard(w); conns.discard(tw)
async def ctl():
    global blocked
    while True:
        await asyncio.sleep(0.05)
        if os.path.exists(CTL):
            cmd = open(CTL).read().strip(); os.remove(CTL)
            if "block" == cmd: blocked = True
            if "unblock" == cmd: blocked = False
            if "drop" in cmd:
                for c in list(conns):
                    try: c.transport.abort()
                    except Exception: pass
            if cmd == "dropblock": blocked = True
async def main():
    s = await asyncio.start_server(handle, "127.0.0.1", LPORT)
    await asyncio.gather(s.serve_forever(), ctl())
asyncio.run(main())
