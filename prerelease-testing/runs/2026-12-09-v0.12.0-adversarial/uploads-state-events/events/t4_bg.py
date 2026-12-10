import asyncio, json, time, sys
from rawlib import *
from t2_hostile import rpc
def res(c, n0):
    out = []
    for m in c.msgs[n0:]:
        if m.get("results"): out.append(m["results"])
    return out
async def main():
    c = await Client("c").connect()
    async def step(label, coro_list, wait):
        n0 = len(c.msgs)
        for name, payload, rid in coro_list:
            await c.ev(name, payload, rid=rid)
        await asyncio.sleep(wait)
        print(f"## {label}: count={c.app().get('count_rx_state_')} results={json.dumps(res(c, n0))[:300]}")
    await step("bg_write_unlocked alone", [("bg_write_unlocked", None, "a")], 0.5)
    await step("fg slow holds lock + bg_write_unlocked", [("slow", {"secs": 2.0}, "b1"), ("bg_write_unlocked", None, "b2")], 3)
    await step("bg_hold_lock + bg_write_unlocked", [("bg_hold_lock", None, "c1"), ("bg_write_unlocked", None, "c2")], 4)
    await step("bg_gather", [("bg_gather", None, "d")], 2.5)
    await step("bg_child_task", [("bg_child_task", None, "e")], 1.5)
    await step("bg_stale + inc", [("bg_stale", None, "f1"), ("inc", None, "f2")], 3)
    await step("outer (await handler inline)", [("outer", None, "g")], 0.5)
    await step("outer_boom", [("outer_boom", None, "h")], 0.5)
    await step("bg_await_fg", [("bg_await_fg", None, "i")], 2.5)
    await step("yield_values", [("yield_values", None, "j")], 0.5)
    await step("ret_dict", [("ret_dict", None, "k")], 0.5)
    await step("ret_self_handler", [("ret_self_handler", None, "l")], 0.5)
    await step("gen_boom", [("gen_boom", None, "m")], 0.5)
    await step("bg_boom", [("bg_boom", None, "n")], 0.5)
    await step("chain", [("chain", None, "o")], 0.5)
    await step("chain_yield", [("chain_yield", None, "p")], 0.5)
    await step("bg_script (raw client can't answer; expect waits)", [("bg_script", None, "q")], 1)
    await step("dup request id", [("inc", None, "dup"), ("inc", None, "dup")], 0.5)
    print("stats", await rpc(c, "stats"))
    await c.close()
asyncio.run(main())
