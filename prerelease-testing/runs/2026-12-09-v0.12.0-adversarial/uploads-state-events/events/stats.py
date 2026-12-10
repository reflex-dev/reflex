import asyncio
from rawlib import *
from t2_hostile import rpc
async def main():
    v = await Client("v").connect()
    print(await rpc(v, "stats"))
    await v.close()
asyncio.run(main())
