import asyncio, json
from rawlib import *
async def main():
    c = await Client("c1", verbose=False).connect()
    print("token", c.token, "session", bool(c.session_token))
    await c.ev("inc", rid="r1"); await asyncio.sleep(0.3)
    print("count", c.app().get("count_rx_state_"), "keys", list(c.app().keys()))
    n0 = len(c.msgs)
    tests = {
      "not_decorated": ("not_decorated", {}),
      "_private": ("_private", {}),
      "dunder": ("__init__", {}),
      "get_state": ("get_state", {"state_cls": "x"}),
      "reset": ("reset", {}),
      "_clean": ("_clean", {}),
      "unknown": ("nope", {}),
      "unknown_state": (S + ".zzz.inc", {}),
      "extra_key": ("inc", {"bogus": 1}),
      "self_key": ("inc", {"self": 1}),
      "add_str": ("add", {"n": "5"}),
      "add_list": ("add", {"n": [1,2]}),
      "add_float": ("add", {"n": 1.5}),
      "add_none": ("add", {"n": None}),
      "add_bigstr": ("add", {"n": "9"*5000}),
      "payload_list": ("inc", [1,2,3]),
      "payload_str": ("inc", "abc"),
      "set_is_hydrated": (S + ".set_is_hydrated", {"value": False}),
      "update_vars_admin": (S + ".update_vars_internal_state.update_vars_internal", {"vars": {A + ".is_admin": True, A + "._secret": "pwn", A + ".count": 999}}),
      "update_vars_admin2": (S + ".update_vars_internal_state.update_vars_internal", {"vars": {A + ".is_admin_rx_state_": True, A + "._secret_rx_state_": "pwn", A + ".count_rx_state_": 999}}),
      "setvar": ("setvar", {"var_name": "is_admin", "value": True}),
      "set_count": ("set_count", {"value": 5}),
    }
    for label, (name, payload) in tests.items():
        n = len(c.msgs)
        try:
            await c.ev(name, payload, rid="t-" + label)
        except Exception as e:
            print(label, "EMIT EXC", e)
        await asyncio.sleep(0.4)
        new = c.msgs[n:]
        summ = []
        for m in new:
            if m.get("results"): summ.append(("res", m["results"]))
            if m.get("delta"): summ.append(("delta", {k.split(".")[-1]: v for k, v in m["delta"].items()}))
            if m.get("events"): summ.append(("events", [e["name"] for e in m["events"]]))
        print(f"{label:20s} connected={c.sio.connected} ->", json.dumps(summ)[:350])
    print("final", {k: v for k, v in c.app().items()})
    await c.close()
asyncio.run(main())
