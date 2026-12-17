"""R2: time for StateManagerRedis.modify_state to fail with Redis down, per phase, on the published package and
with the client built the way PR #8327 builds it (FailFastRetry from that branch, same backoff and retries).
env: PORT, PR8327=1"""
import asyncio, os, subprocess, time, traceback
PORT = int(os.environ.get("PORT", "6391"))
os.environ["SM"] = "redis"; os.environ["QA_REDIS_URL"] = f"redis://127.0.0.1:{PORT}"
import h  # noqa
import reflex as rx
from reflex.istate.manager.redis import StateManagerRedis
from reflex.utils import prerequisites
import importlib.metadata as md

class S(rx.State):
    n: int = 0

def client():
    if os.environ.get("PR8327") != "1":
        return prerequisites.get_redis(), "published"
    from redis.asyncio import BlockingConnectionPool, Redis
    from redis.backoff import EqualJitterBackoff
    from redis.exceptions import ConnectionError, ReadOnlyError, TimeoutError
    from pr8327_redis_retry import FailFastRetry
    retry = FailFastRetry(EqualJitterBackoff(cap=1.0, base=0.1), retries=8, supported_errors=(ConnectionError, TimeoutError, ReadOnlyError))
    pool = BlockingConnectionPool.from_url(f"redis://127.0.0.1:{PORT}", retry=retry, socket_timeout=None)
    return Redis(connection_pool=pool), "PR #8327 retry class"

async def main():
    rp = subprocess.Popen(["redis-server", "--port", str(PORT), "--bind", "127.0.0.1", "--save", "", "--appendonly", "no"], stdout=subprocess.DEVNULL, start_new_session=True)
    time.sleep(0.5)
    r, how = client()
    m = StateManagerRedis(redis=r)
    tok = rx.BaseStateToken(ident="dead1", cls=S)
    async with m.modify_state(tok) as root:
        (await root.get_state(S)).n += 1
    marks = {}
    ow, orl = m._wait_lock, m._release_lock
    async def w(*a):
        t = time.monotonic()
        try: return await ow(*a)
        finally: marks["acquire"] = time.monotonic() - t
    async def rl(*a):
        t = time.monotonic()
        try: return await orl(*a)
        finally: marks["release"] = time.monotonic() - t
    m._wait_lock, m._release_lock = w, rl
    rp.kill(); rp.wait()
    t0 = time.monotonic()
    try:
        async with m.modify_state(tok) as root:
            (await root.get_state(S)).n += 1
        res = "ok?!"
    except Exception as e:
        res = f"{type(e).__name__} (context={type(e.__context__).__name__ if e.__context__ else None})"
    print(f"reflex {md.version('reflex')} [{how}]: failed after {time.monotonic()-t0:.2f}s: {res}; " + ", ".join(f"{k} {v:.2f}s" for k, v in marks.items()), flush=True)
    os._exit(0)
asyncio.run(main())
