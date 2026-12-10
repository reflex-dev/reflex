import asyncio, uuid, socketio
URL = "http://localhost:8953"; S = "reflex___state____state"; A = S + ".evapp___evapp____state"
async def main():
    sio = socketio.AsyncClient(reconnection=False)
    await sio.connect(URL + "?token=" + str(uuid.uuid4()), namespaces=["/_event"], socketio_path="/_event", transports=["websocket"], headers={"Cookie": "auth_session=SUPERSECRETCOOKIEVALUE123", "Authorization": "Bearer SECRETBEARER456"},
        auth={"event": {"name": S + ".hydrate_and_load", "payload": {"hashes": []}, "router_data": {"pathname": "/", "asPath": "/"}}})
    await asyncio.sleep(0.5)
    await sio.emit("event", {"name": A + ".renamed_handler_from_stale_frontend", "payload": {"password": "hunter2PAYLOADSECRET"}, "router_data": {"pathname": "/"}}, namespace="/_event")
    await asyncio.sleep(1); await sio.disconnect()
asyncio.run(main())
