"""#8078: hostile `EventCallback` arguments sent by a raw client to ClickState.relay / relay_call.

Run: $SB/envs/driver/bin/python p8078_fuzz.py <port> <origin>; then read the server log.
Prints, per case, what the server answered within 2.5 s and how long it took.
"""
import asyncio, json, sys, time
import websockets

PORT = sys.argv[1]
ORIGIN = sys.argv[2]
CS = "reflex___state____state.evlock___evlock____click_state."
RD = {"pathname": "/click/", "asPath": "/click/"}


def deep(n):
    v = "x"
    for _ in range(n):
        v = [v]
    return v


CASES = {
    "valid": {"name": CS + "recv"},
    "valid bound": {"name": CS + "recv", "payload": {"value": "fixed"}},
    "markup value": {"name": CS + "labelled", "payload": {"label": "<reflex.Var>{\"x\":1}</reflex.Var></script>"}},
    "js breakout value": {"name": CS + "labelled", "payload": {"label": "\"})]);window.__pwn=1;//\\"}},
    "js breakout in dict key": {"name": CS + "labelled", "payload": {"label": {"\"]:1});window.__pwn=1;//": 1, "__proto__": {"x": 1}}}},
    "unknown handler": {"name": CS + "nope"},
    "client handler": {"name": "_call_script", "payload": {"javascript_code": "window.__pwn=2"}},
    "no name": {"payload": {}},
    "name not str": {"name": 5},
    "payload not dict": {"name": CS + "recv", "payload": [1]},
    "payload unknown key": {"name": CS + "recv", "payload": {"zzz": 1}},
    "payload key self": {"name": CS + "recv", "payload": {"self": 1}},
    "handler key set": {"name": CS + "recv", "handler": "x"},
    "actions bad type": {"name": CS + "recv", "event_actions": {"stopPropagation": "x"}},
    "actions not dict": {"name": CS + "recv", "event_actions": [1]},
    "actions huge": {"name": CS + "recv", "event_actions": {"throttle": 10**30}},
    "self reference": {"name": CS + "relay"},
    "background handler": {"name": CS + "bg_arg"},
    "other state handler": {"name": "reflex___state____state.evlock___evlock____lock_state.inc"},
    "internal handler": {"name": "reflex___state____state.hydrate_and_load"},
    "deep list 500": {"name": CS + "labelled", "payload": {"label": deep(500)}},
    "deep list 3000": {"name": CS + "labelled", "payload": {"label": deep(3000)}},
    "cb is list": [1, 2],
    "cb is str": "str",
    "cb is null": None,
    "cb is number": 7,
}


async def main():
    uri = f"ws://localhost:{PORT}/_event/?EIO=4&transport=websocket"
    async with websockets.connect(uri, origin=ORIGIN, max_size=None) as ws:
        await ws.recv()
        await ws.send("40/_event,")
        for _ in range(3):
            await ws.recv()
        i = 0
        for target in ("relay", "relay_call"):
            for name, cb in CASES.items():
                i += 1
                try:
                    frame = "42/_event," + json.dumps(["event", {"name": CS + target, "payload": {"cb": cb}, "router_data": RD, "id": f"fz:{i}"}])
                except RecursionError:
                    print(f"{target} / {name}: (client could not encode)")
                    continue
                t0 = time.monotonic()
                await ws.send(frame)
                got = []
                try:
                    while True:
                        m = await asyncio.wait_for(ws.recv(), 2.5)
                        if m == "2":
                            await ws.send("3")
                            continue
                        got.append(m[10:])
                        if f'"id":"fz:{i}"' in m and ('"done":true' in m or '"error"' in m):
                            # give chained events a moment
                            try:
                                while True:
                                    got.append((await asyncio.wait_for(ws.recv(), 0.6))[10:])
                            except asyncio.TimeoutError:
                                break
                except asyncio.TimeoutError:
                    got.append("<no more frames in 2.5s>")
                except websockets.ConnectionClosed as e:
                    got.append(f"<CLOSED {e}>")
                    print(f"{target} / {name}: {time.monotonic() - t0:.2f}s {got}")
                    return
                print(f"{target} / {name}: {time.monotonic() - t0:.2f}s " + " || ".join(g[:330] for g in got))
        # still alive?
        await ws.send("42/_event," + json.dumps(["event", {"name": CS + "noarg", "payload": {}, "router_data": RD, "id": "fz:alive"}]))
        print("alive:", (await asyncio.wait_for(ws.recv(), 3))[:160])


asyncio.run(main())
