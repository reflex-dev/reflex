"""H14: redis-py >= 8.0 caps the default async pool at 100 connections (was 2**31). Reflex's default
client (REFLEX_REDIS_MAX_CONNECTIONS unset) assumes it is uncapped: a burst of >100 concurrent state
operations in one worker fails events with MaxConnectionsError."""
import asyncio, os, collections, redis, h, reflex as rx
from h import *
from reflex.utils import prerequisites
N = int(os.environ.get("N", 400))
class S(rx.State):
    n: int = 0
    @rx.event
    def inc(self): self.n += 1
async def main():
    from reflex.istate.manager import StateManager
    mgr = StateManager.create()          # exactly what an app gets with REFLEX_REDIS_URL set
    print("redis-py", redis.__version__, "manager", type(mgr).__name__, "pool", type(mgr.redis.connection_pool).__name__, "max_connections", mgr.redis.connection_pool.max_connections)
    async with running(manager=mgr) as (app, ns):
        res = await asyncio.gather(*[fire(app, f"client{i}", S.inc()) for i in range(N)], return_exceptions=True)
        c = collections.Counter(type(r).__name__ if isinstance(r, BaseException) else "ok" for r in res)
        print(f"{N} clients, one event each, concurrently:", dict(c))
        os._exit(0)
asyncio.run(main())
