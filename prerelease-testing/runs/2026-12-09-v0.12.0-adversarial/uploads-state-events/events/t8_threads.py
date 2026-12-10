import asyncio, json
from rawlib import *
async def main():
    c = await Client("c").connect()
    for h in ["exec_write", "pool_write", "to_thread_write", "raw_thread_write", "task_write", "bg_exec_write"]:
        n0 = len(c.msgs)
        await c.ev(h, rid="r-" + h); await asyncio.sleep(0.8)
        res = [m["results"] for m in c.msgs[n0:] if m.get("results")]
        print(f"{h:18s} count={c.app().get('count_rx_state_')} results={json.dumps(res)}")
    await c.close()
asyncio.run(main())
