"""1210/F-015 (#8138): time for one StateManagerRedis.modify_state to fail when Redis goes down after the client connected.
A probe-owned redis on PORT is started, one modify succeeds, redis is killed, then modify_state again."""
import asyncio, os, subprocess, time, traceback
PORT = int(os.environ.get("PORT", "8913"))
os.environ["SM"] = "redis"; os.environ["QA_REDIS_URL"] = f"redis://127.0.0.1:{PORT}"
import h  # noqa
import reflex as rx
from reflex.istate.manager.redis import StateManagerRedis
from reflex.utils import prerequisites
import importlib.metadata as md

class S(rx.State):
    n: int = 0

async def main():
    rp = subprocess.Popen(["redis-server", "--port", str(PORT), "--bind", "127.0.0.1", "--save", "", "--appendonly", "no"], stdout=subprocess.DEVNULL, start_new_session=True)
    time.sleep(0.5)
    m = StateManagerRedis(redis=prerequisites.get_redis())
    tok = rx.BaseStateToken(ident="dead1", cls=S)
    async with m.modify_state(tok) as root:
        (await root.get_state(S)).n += 1
    rp.kill(); rp.wait()
    t0 = time.monotonic()
    try:
        async with m.modify_state(tok) as root:
            (await root.get_state(S)).n += 1
        r = "ok?!"
    except Exception as e:
        frames = [f"{f.name}" for f in traceback.extract_tb(e.__traceback__) if "reflex" in f.filename][-3:]
        ctx = type(e.__context__).__name__ if e.__context__ else None
        r = f"{type(e).__name__}: {str(e)[:70]} | last reflex frames={frames} | context={ctx}"
    print(f"reflex {md.version('reflex')}: modify_state with redis down raised after {time.monotonic()-t0:.2f}s: {r}", flush=True)
    os._exit(0)

asyncio.run(main())
