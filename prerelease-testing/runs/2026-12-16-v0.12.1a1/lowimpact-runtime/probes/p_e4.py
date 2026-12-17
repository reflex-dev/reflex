"""E4: socket events with extra positional args over a raw engine.io websocket. argv: port origin"""
import asyncio, json, sys, websockets
BP, ORIGIN = sys.argv[1], sys.argv[2]
FRAMES = ['42/_event,["client_error",1,2,3]', '42/_event,["client_error",{"message":"m"},2]', '42/_event,["event",{"name":"x"},2,3]', '42/_event,["ping",1,2]']
async def main():
    async with websockets.connect(f"ws://localhost:{BP}/_event/?EIO=4&transport=websocket", origin=ORIGIN, max_size=None) as ws:
        await ws.recv(); await ws.send("40/_event," + json.dumps({"token": "qa-e4-token"}))
        for f in FRAMES:
            await ws.send(f); await asyncio.sleep(0.3)
        await asyncio.sleep(1)
asyncio.run(main())
