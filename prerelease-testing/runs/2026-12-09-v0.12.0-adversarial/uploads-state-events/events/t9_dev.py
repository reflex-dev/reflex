import asyncio, json, os, time
import rawlib
rawlib.URL = "http://localhost:8957"
from rawlib import *
async def main():
    c = await Client("c", url="http://localhost:8957").connect(headers={"Origin": "http://localhost:3000"})
    print("connected", c.sio.connected, "token", bool(c.token))
    for h, p in [("exec_append", None), ("exec_alias", None), ("exec_write", None), ("block", {"secs": 0.6}), ("block_async", {"secs": 0.6}), ("boom", None), ("ret_self_handler", None), ("nope", None), ("inc", {"bogus": 1})]:
        n0 = len(c.msgs)
        await c.ev(h, p, rid="r-" + h); await asyncio.sleep(1.2)
        res = [m["results"] for m in c.msgs[n0:] if m.get("results")]
        print(f"{h:18s} results={json.dumps(res)[:600]}")
    # hot reload: queue slow events then touch the app file
    for i in range(3): await c.ev("slow", {"secs": 3.0}, rid="s%d" % i)
    await c.ev("bg_forever")
    await asyncio.sleep(1)
    os.utime("appdev/evapp/evapp.py")
    n0 = len(c.msgs)
    await asyncio.sleep(12)
    print("after hot reload: connected", c.sio.connected, "results", json.dumps([m["results"] for m in c.msgs[n0:] if m.get("results")]))
    await c.close()
asyncio.run(main())
