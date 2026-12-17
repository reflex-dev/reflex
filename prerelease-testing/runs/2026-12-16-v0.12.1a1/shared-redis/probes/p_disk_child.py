"""Child: write a large substate (Big, ~SIZE strings) and a small one to the disk manager in a loop."""
import asyncio, os, sys
import diskmod
import reflex as rx
from reflex.istate.manager.disk import StateManagerDisk
SIZE = int(os.environ.get("SIZE", "400000"))

async def main():
    mgr = StateManagerDisk()
    tok = rx.BaseStateToken(ident="disk-token-1", cls=diskmod.Big)
    i = int(os.environ.get("START", "0"))
    while True:
        root = await mgr.get_state(tok)
        big = await root.get_state(diskmod.Big)
        small = await root.get_state(diskmod.Small)
        big.gen = i
        big.blob = [f"{i:08d}-{j:08d}" for j in range(SIZE)]
        small.gen = i
        await mgr.set_state_for_substate(tok, root)
        print(i, flush=True)
        i += 1

asyncio.run(main())
