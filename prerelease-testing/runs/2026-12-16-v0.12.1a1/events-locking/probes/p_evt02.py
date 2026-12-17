"""EVT-02: `client_error` emitted with no payload / malformed payloads over a raw engine.io websocket.

Run: $SB/envs/driver/bin/python p_evt02.py <backend-port> <frontend-origin> ; then grep the server log for a Traceback.
"""
import asyncio, json, sys
import websockets

BP = sys.argv[1]
ORIGIN = sys.argv[2] if len(sys.argv) > 2 else "http://localhost:3140"


async def session(linked: bool, frames):
    uri = f"ws://localhost:{BP}/_event/?EIO=4&transport=websocket"
    async with websockets.connect(uri, origin=ORIGIN, max_size=None) as ws:
        print("  open:", (await ws.recv())[:60])
        await ws.send("40/_event," + (json.dumps({"token": "qa-evt02-token"}) if linked else ""))
        got = []
        for f in frames:
            await ws.send(f)
        try:
            while True:
                m = await asyncio.wait_for(ws.recv(), 1.5)
                got.append(m[:90])
        except (asyncio.TimeoutError, websockets.ConnectionClosed) as e:
            got.append(f"<{type(e).__name__}>")
        print("  recv:", got[:6])


FRAMES = [
    '42/_event,["client_error"]',
    '42/_event,["client_error",null]',
    '42/_event,["client_error","str"]',
    '42/_event,["client_error",[1,2]]',
    '42/_event,["client_error",{}]',
    '42/_event,["client_error",{"message":"qa-evt02 marker","stack":"s"}]',
    '42/_event,["client_error",1,2,3]',
]


async def main():
    for linked in (False, True):
        print("linked token:" if linked else "no token:")
        await session(linked, FRAMES)


asyncio.run(main())
