"""Harness: in-process App + event processor on a chosen state manager."""
import asyncio, contextlib, os, sys, tempfile, logging
KIND = os.environ.get("SM", "memory")
REDIS_URL = os.environ.get("QA_REDIS_URL", "redis://127.0.0.1:8911")
if KIND == "redis":  # the Redis manager gets the client an app gets (prerequisites.get_redis reads this)
    os.environ.setdefault("REFLEX_REDIS_URL", REDIS_URL)
os.environ.setdefault("REFLEX_STATES_WORKDIR", tempfile.mkdtemp(prefix="states"))
import reflex as rx
assert "/envs/" in rx.__file__, rx.__file__  # a published venv, never a checkout
from reflex.app import App
from reflex_base.event import Event
from reflex_base.constants import RouteVar
from reflex.istate.manager.memory import StateManagerMemory
from reflex.istate.manager.disk import StateManagerDisk
from reflex.istate.manager.redis import StateManagerRedis

class FakeTM:
    def _reset_instance_id(self): pass
    async def is_token_connected(self, token): return True

class FakeNS:
    def __init__(self):
        self._token_manager = FakeTM()
        self.updates = []
    async def emit_update(self, update, token, suppress_warnings=False, **kw):
        self.updates.append((token, update))

def make_manager(kind=None, **kw):
    kind = kind or KIND
    if kind == "memory":
        return StateManagerMemory()
    if kind == "disk":
        return StateManagerDisk()
    if kind == "redis":
        from reflex.utils import prerequisites
        return StateManagerRedis(redis=prerequisites.get_redis(), **kw)
    raise ValueError(kind)

@contextlib.asynccontextmanager
async def running(app=None, manager=None, **kw):
    app = app or App()
    ns = FakeNS()
    app._event_namespace = ns
    app._state_manager = manager or make_manager(**kw)
    import reflex.utils.prerequisites as p
    from unittest import mock
    m = mock.Mock(); m.app = app
    p.get_app = lambda *a, **k: m
    async with app._setup_event_processor():
        try:
            yield app, ns
        finally:
            pass
    await app._state_manager.close()

def ev(spec, token, **rd):
    router_data = {RouteVar.PATH: "/", RouteVar.ORIGIN: "/", RouteVar.QUERY: {}, RouteVar.CLIENT_TOKEN: token, **rd}
    return Event.from_event_type(spec, router_data=router_data)[0]

async def fire(app, token, spec, wait=True):
    futs = await app._event_processor.enqueue(token, ev(spec, token))
    if wait:
        return await asyncio.wait_for(futs[0] if isinstance(futs, (list, tuple)) else futs, 15)
    return futs
