import asyncio, uuid, socketio
URL = "http://localhost:8953"; S = "reflex___state____state"; A = S + ".evapp___evapp____state"
async def main():
    sio = socketio.AsyncClient(reconnection=False)
    await sio.connect(URL + "?token=" + str(uuid.uuid4()), namespaces=["/_event"], socketio_path="/_event", transports=["websocket"],
        auth={"event": {"name": S + ".hydrate_and_load", "payload": {"hashes": []}, "router_data": {"pathname": "/", "asPath": "/"}}})
    await asyncio.sleep(0.5)
    for h in ["exec_write", "pool_write", "to_thread_write", "raw_thread_write", "task_write", "bg_exec_write"]:
        await sio.emit("event", {"name": A + "." + h, "payload": {}, "router_data": {"pathname": "/"}}, namespace="/_event")
        await asyncio.sleep(0.8)
    await sio.disconnect()
asyncio.run(main())
