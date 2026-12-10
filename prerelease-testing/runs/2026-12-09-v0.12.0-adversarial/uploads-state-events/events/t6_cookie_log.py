import asyncio
from rawlib import *
async def main():
    c = await Client("c").connect(headers={"Origin": URL, "Cookie": "auth_session=SUPERSECRETCOOKIEVALUE123; other=1", "Authorization": "Bearer SECRETBEARER456"})
    await c.ev("renamed_handler_from_stale_frontend", {"password": "hunter2PAYLOADSECRET"})
    await asyncio.sleep(0.5)
    await c.ev("add", {"n": "PAYLOADSECRET789notanint"})
    await asyncio.sleep(0.5)
    await c.close()
asyncio.run(main())
