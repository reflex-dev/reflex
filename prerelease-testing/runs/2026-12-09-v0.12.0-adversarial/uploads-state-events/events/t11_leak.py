import asyncio, json, uuid, time, sys
import socketio
URL = "http://localhost:8953"
S = "reflex___state____state"; A = S + ".evapp___evapp____state"
async def mk():
    sio = socketio.AsyncClient(reconnection=False)
    tok = str(uuid.uuid4())
    await sio.connect(URL + "?token=" + tok, namespaces=["/_event"], socketio_path="/_event", transports=["websocket"],
        auth={"event": {"name": S + ".hydrate_and_load", "payload": {"hashes": []}, "router_data": {"pathname": "/", "asPath": "/"}}})
    await asyncio.sleep(0.5)
    return sio
async def ev(sio, d): await sio.emit("event", d, namespace="/_event")
async def main():
    v = await mk(); a = await mk()
    await ev(v, {"name": A + ".stats", "router_data": {"pathname": "/"}}); await asyncio.sleep(0.5)
    for i in range(5000):
        await ev(a, {"name": [i], "payload": {}})
    await asyncio.sleep(5)
    await ev(v, {"name": A + ".stats", "router_data": {"pathname": "/"}}); await asyncio.sleep(0.5)
    for i in range(5000):
        await ev(a, {"name": A + ".slow", "payload": {"secs": 5.0}, "router_data": {"pathname": "/"}})
    await asyncio.sleep(2)
    await a.disconnect(); await asyncio.sleep(8)
    await ev(v, {"name": A + ".stats", "router_data": {"pathname": "/"}}); await asyncio.sleep(0.5)
    await v.disconnect()
asyncio.run(main())
