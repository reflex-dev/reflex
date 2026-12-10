import asyncio, json, time, sys
from rawlib import *
from t2_hostile import rpc

async def main():
    v = await Client("victim").connect()
    print("baseline", await rpc(v, "stats"))
    a = await Client("attacker").connect()
    N = int(sys.argv[1]) if len(sys.argv) > 1 else 50000
    t = time.time()
    for i in range(N):
        await a.ev("slow", {"secs": 5.0})
    print("sent", N, "slow events in", round(time.time() - t, 1))
    lat = []
    for i in range(5):
        r, dt = await rpc(v, "inc"); lat.append(round(dt, 3)); await asyncio.sleep(0.5)
    print("victim inc latencies during slow-flood:", lat)
    print("stats", await rpc(v, "stats", timeout=30))
    await a.close(); await asyncio.sleep(8)
    print("8s after attacker disconnect", await rpc(v, "stats", timeout=30))
    # CPU flood: inc
    a = await Client("attacker2").connect()
    t = time.time()
    async def flood():
        for i in range(N):
            await a.ev("any_arg", {"x": 1})
    ft = asyncio.create_task(flood())
    lat = []
    for i in range(8):
        r, dt = await rpc(v, "inc", timeout=30); lat.append(round(dt, 3)); await asyncio.sleep(0.3)
    print("victim inc latencies during any_arg flood:", lat)
    await ft
    print("stats", await rpc(v, "stats", timeout=60))
    await a.close(); await v.close()
asyncio.run(main())
