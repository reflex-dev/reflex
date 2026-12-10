import asyncio, sys
from rawlib import *
async def main():
    c = await Client("c").connect()
    await c.ev("bg_forever")
    await c.ev("bg_script")
    for i in range(3): await c.ev("slow", {"secs": 20.0})
    await asyncio.sleep(1.5)
    print("armed")
    await asyncio.sleep(30)
asyncio.run(main())
