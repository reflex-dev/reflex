import asyncio, json, uuid, time, sys
import socketio

URL = "http://localhost:8951"
S = "reflex___state____state"
A = S + ".evapp___evapp____state"

class Client:
    def __init__(self, name="c", token="", url=URL, verbose=False):
        self.name = name; self.token = token; self.url = url
        self.sio = socketio.AsyncClient(reconnection=False)
        self.msgs = []; self.state = {}; self.verbose = verbose
        self.session_token = None
        self.page = str(uuid.uuid4())
        @self.sio.on("event", namespace="/_event")
        async def on_event(update):
            self.msgs.append(update)
            for k, v in (update.get("delta") or {}).items():
                self.state.setdefault(k, {}).update(v)
            if self.verbose: print(self.name, "<<", json.dumps(update)[:300])
        @self.sio.on("new_token", namespace="/_event")
        async def nt(t): self.token = t
        @self.sio.on("session_token", namespace="/_event")
        async def st(t): self.session_token = t
        @self.sio.on("*", namespace="/_event")
        async def any_(ev, *a):
            if self.verbose: print(self.name, "<<*", ev, str(a)[:200])

    async def connect(self, hydrate=True, auth_extra=None, headers=None):
        auth = {"token": self.token, "page": self.page}
        if hydrate:
            auth["event"] = {"name": S + ".hydrate_and_load", "payload": {"hashes": []}, "router_data": {"pathname": "/", "asPath": "/"}}
        if auth_extra: auth.update(auth_extra)
        await self.sio.connect(self.url, namespaces=["/_event"], socketio_path="/_event", transports=["websocket"], auth=auth, headers=headers or {"Origin": self.url})
        await asyncio.sleep(0.5)
        return self

    async def ev(self, name, payload=None, rid=None, router_data=None, raw=None):
        if raw is not None:
            await self.sio.emit("event", raw, namespace="/_event"); return
        d = {"name": name if "." in name else A + "." + name, "router_data": router_data if router_data is not None else {"pathname": "/", "asPath": "/"}}
        if payload is not None: d["payload"] = payload
        if rid: d["id"] = rid
        await self.sio.emit("event", d, namespace="/_event")

    def app(self): return self.state.get(A, {})
    async def close(self):
        try: await self.sio.disconnect()
        except Exception: pass
