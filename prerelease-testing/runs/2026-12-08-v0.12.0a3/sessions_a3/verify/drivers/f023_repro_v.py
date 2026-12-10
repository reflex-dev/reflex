import os, sys, reflex as _rx; assert os.environ["QA_VENV"] in _rx.__file__, _rx.__file__; print("reflex from", _rx.__file__, "flag", sys.flags.thread_inherit_context, "gil", sys._is_gil_enabled())
"""Repro FINDING-023 at app level."""
import asyncio
import contextvars
import dataclasses
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock

os.environ["REFLEX_SESSION_TOKEN_MODE"] = "enforce"
import reflex as rx
from reflex.app import App
from reflex.istate.manager.memory import StateManagerMemory
from reflex_base.event.processor import EventProcessor
from reflex_base.session import SessionTokenManager
from reflex_base.state.token import BaseStateToken
from reflex_base.utils.exceptions import SessionAuthorizationError


class S(rx.State):
    """State."""


async def main():
    app = App(_state=S)
    app._state_manager = StateManagerMemory()
    app._event_namespace = AsyncMock()
    manager = SessionTokenManager("t", secrets=(b"s" * 32,))
    sa, sb = manager.create(), manager.create()
    ta, tb = manager.create_client_token(sa), manager.create_client_token(sb)
    processor = app._event_processor = EventProcessor()
    processor.configure(state_manager=app.state_manager)
    loop = asyncio.get_running_loop()

    async def poke(token):
        try:
            async with app.modify_state(BaseStateToken(ident=token, cls=S)):
                return "ok"
        except SessionAuthorizationError:
            return "rejected"

    def from_thread(token):
        return asyncio.run_coroutine_threadsafe(poke(token), loop).result()

    async def in_thread(token, **kwargs):
        fut = loop.create_future()
        def target():
            res = from_thread(token)
            loop.call_soon_threadsafe(fut.set_result, res)
        threading.Thread(target=target, **kwargs).start()
        return await fut

    async def request(session, fn):
        async def run():
            with dataclasses.replace(processor._root_context, session_token=session):
                return await fn()
        return await asyncio.create_task(run(), context=contextvars.Context())

    r = {}
    async with processor:
        r["lifespan to_thread"] = await asyncio.to_thread(from_thread, ta)
        r["lifespan create_task"] = await asyncio.create_task(poke(ta))
        r["lifespan plain thread"] = await in_thread(ta)
        r["no session, default executor (worker from lifespan to_thread)"] = await request(None, lambda: loop.run_in_executor(None, from_thread, tb))
        pool = ThreadPoolExecutor(1)
        r["A, pool (creates worker)"] = await request(sa, lambda: loop.run_in_executor(pool, from_thread, ta))
        r["B, pool worker from A, A's token"] = await request(sb, lambda: loop.run_in_executor(pool, from_thread, ta))
        r["A, plain thread"] = await request(sa, lambda: in_thread(ta))
        r["A, thread with copy_context"] = await request(sa, lambda: in_thread(ta, context=contextvars.copy_context()))
        r["A, to_thread"] = await request(sa, lambda: asyncio.to_thread(from_thread, ta))
    print(json.dumps(r, indent=1))


asyncio.run(main())
