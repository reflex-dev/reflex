"""EVT-02: emit client_error with no / malformed payload over a raw engine.io websocket.

usage: evt02_client_error.py <ws_base e.g. ws://localhost:3226> <origin e.g. http://localhost:3226>
"""
import asyncio, sys
import websockets


async def main(ws_base, origin):
    url = ws_base.rstrip("/") + "/_event/?EIO=4&transport=websocket"
    async with websockets.connect(url, origin=origin, proxy=None) as ws:
        print("open:", (await ws.recv())[:120])
        await ws.send("40/_event,")
        try:
            print("connect reply:", (await asyncio.wait_for(ws.recv(), 5))[:200])
        except asyncio.TimeoutError:
            print("connect reply: <timeout>")
        for pkt in ['42/_event,["client_error"]', '42/_event,["client_error",null]', '42/_event,["client_error","x"]', '42/_event,["client_error",{"message":"m"}]']:
            await ws.send(pkt)
            print("sent", pkt)
        try:
            while True:
                m = await asyncio.wait_for(ws.recv(), 3)
                print("recv:", m[:200])
                if m == "2":
                    await ws.send("3")
        except (asyncio.TimeoutError, websockets.ConnectionClosed) as e:
            print("end:", type(e).__name__)

asyncio.run(main(*sys.argv[1:]))
