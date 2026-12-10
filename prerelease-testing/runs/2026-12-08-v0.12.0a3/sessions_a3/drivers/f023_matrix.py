"""FINDING-023 / #8170 in-process attack matrix (app level), extending fix-f023/repro.py.

usage (cwd = a neutral dir, NOT the reflex checkout):
  QA_VENV=/qa/envs/<venv>/ <venv>/bin/python [-X thread_inherit_context=0|1] f023_matrix.py

Each "request" runs in a fresh task context holding an EventContext with that request's session (as
SessionMiddleware does), plus a user ContextVar (request id) and an otel-like ContextVar.
Prints one JSON object: case -> "ok" | "rejected" | other.
"""

import asyncio
import contextvars
import dataclasses
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock

os.environ["REFLEX_SESSION_TOKEN_MODE"] = "enforce"
ORIG_START = threading.Thread.__dict__["start"]  # before reflex patches it
import reflex as rx

assert os.environ.get("QA_VENV", "/qa/envs/") in rx.__file__, rx.__file__
from importlib.metadata import version

from reflex.app import App
from reflex.istate.manager.memory import StateManagerMemory
from reflex_base.event.context import EventContext
from reflex_base.event.processor import EventProcessor
from reflex_base.session import SessionTokenManager
from reflex_base.state.token import BaseStateToken
from reflex_base.utils.exceptions import SessionAuthorizationError

USER_VAR = contextvars.ContextVar("qa_request_id", default=None)
OTEL_LIKE = contextvars.ContextVar("qa_otel_current_context", default=None)
PY314 = sys.version_info >= (3, 14)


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
        return asyncio.run_coroutine_threadsafe(poke(token), loop).result(10)

    def ctx_report():
        """What a thread sees of the contextvars."""
        return {
            "user": USER_VAR.get(),
            "otel": OTEL_LIKE.get(),
            "event_ctx": EventContext._context_var.get(None) is not None,
        }

    async def in_thread(fn, *, cls=threading.Thread, nested=False, **kwargs):
        """Run fn() in a new thread (or a thread started from a new thread), await its result."""
        fut = loop.create_future()

        def deliver(res):
            loop.call_soon_threadsafe(fut.set_result, res)

        def target():
            try:
                if nested:
                    inner = threading.Thread(target=lambda: deliver(fn()))
                    inner.start()
                else:
                    deliver(fn())
            except Exception as e:  # noqa: BLE001
                deliver(f"ERR {type(e).__name__}: {e}")

        if cls is threading.Timer:
            threading.Timer(0.01, target).start()
        else:
            cls(target=target, **kwargs).start()
        return await fut

    async def call_soon_from_thread(token, **kwargs):
        """A thread schedules a callback on the loop that starts the poke (call_soon_threadsafe captures context)."""
        res = loop.create_future()

        def target():
            def cb():
                t = asyncio.ensure_future(poke(token))
                t.add_done_callback(lambda t: res.set_result(t.result()))

            loop.call_soon_threadsafe(cb)

        threading.Thread(target=target, **kwargs).start()
        return await res

    async def request(session, fn, rid):
        async def run():
            USER_VAR.set(rid)
            OTEL_LIKE.set({"trace": rid})
            with dataclasses.replace(processor._root_context, session_token=session):
                return await fn()

        return await asyncio.create_task(run(), context=contextvars.Context())

    r = {
        "python": sys.version.split()[0],
        "gil_disabled": bool(getattr(sys, "_is_gil_enabled", lambda: True)() is False),
        "thread_inherit_context": getattr(sys.flags, "thread_inherit_context", None),
        "reflex": version("reflex"),
        "Thread.start replaced": threading.Thread.start is not ORIG_START,
        "Thread.start qualname": threading.Thread.start.__qualname__,
    }
    async with processor:
        # Lifespan (SYSTEM) first, so the default executor's first worker is created by a lifespan to_thread.
        r["L1 lifespan to_thread"] = await asyncio.to_thread(from_thread, ta)
        r["L2 lifespan create_task"] = await asyncio.create_task(poke(ta))
        r["L3 lifespan plain thread"] = await in_thread(lambda: from_thread(ta))
        r["L4 lifespan Timer"] = await in_thread(lambda: from_thread(ta), cls=threading.Timer)
        r["R0 no session, default executor (worker from lifespan to_thread), B token"] = await request(
            None, lambda: loop.run_in_executor(None, from_thread, tb), "rid-none"
        )
        pool = ThreadPoolExecutor(1)
        r["R1 A, pool worker created in A's request, A token"] = await request(
            sa, lambda: loop.run_in_executor(pool, from_thread, ta), "rid-A"
        )
        r["R2 B, pool worker from A, A token"] = await request(
            sb, lambda: loop.run_in_executor(pool, from_thread, ta), "rid-B"
        )
        r["R3 no session, pool worker from A, A token"] = await request(
            None, lambda: loop.run_in_executor(pool, from_thread, ta), "rid-none"
        )
        r["R4 A, plain thread, A token"] = await request(sa, lambda: in_thread(lambda: from_thread(ta)), "rid-A")
        r["R6 A, thread running ctx.run(copy_context()), A token"] = await request(
            sa,
            lambda: (lambda c: in_thread(lambda: c.run(from_thread, ta)))(contextvars.copy_context()),
            "rid-A",
        )
        if PY314:
            r["R5 A, Thread(context=copy_context()), A token"] = await request(
                sa, lambda: in_thread(lambda: from_thread(ta), context=contextvars.copy_context()), "rid-A"
            )
            r["R5b B, Thread(context=copy_context()), A token"] = await request(
                sb, lambda: in_thread(lambda: from_thread(ta), context=contextvars.copy_context()), "rid-B"
            )
            r["R12 A, Thread(context=copy) starts a plain thread, A token"] = await request(
                sa,
                lambda: in_thread(lambda: from_thread(ta), nested=True, context=contextvars.copy_context()),
                "rid-A",
            )
            r["R14 A, Thread(context=copy) -> call_soon_threadsafe, A token"] = await request(
                sa, lambda: call_soon_from_thread(ta, context=contextvars.copy_context()), "rid-A"
            )
        r["R7 A, to_thread, A token"] = await request(sa, lambda: asyncio.to_thread(from_thread, ta), "rid-A")
        r["R8 B, to_thread, A token"] = await request(sb, lambda: asyncio.to_thread(from_thread, ta), "rid-B")
        r["R9 B, to_thread, B token"] = await request(sb, lambda: asyncio.to_thread(from_thread, tb), "rid-B")
        r["R10 A, threading.Timer, A token"] = await request(
            sa, lambda: in_thread(lambda: from_thread(ta), cls=threading.Timer), "rid-A"
        )
        r["R11 A, thread started from a thread, A token"] = await request(
            sa, lambda: in_thread(lambda: from_thread(ta), nested=True), "rid-A"
        )
        r["R13 A, plain thread -> call_soon_threadsafe, A token"] = await request(
            sa, lambda: call_soon_from_thread(ta), "rid-A"
        )
        # A new default executor whose first worker is created by A's asyncio.to_thread, then reused.
        loop.set_default_executor(ThreadPoolExecutor(1))
        r["R15 A, to_thread creates the new default worker, A token"] = await request(
            sa, lambda: asyncio.to_thread(from_thread, ta), "rid-A"
        )
        r["R16 no session, default executor (worker from A's to_thread), A token"] = await request(
            None, lambda: loop.run_in_executor(None, from_thread, ta), "rid-none"
        )
        r["R17 B, default executor (worker from A's to_thread), A token"] = await request(
            sb, lambda: loop.run_in_executor(None, from_thread, ta), "rid-B"
        )
        # Same with a worker created by run_in_executor in A's request.
        loop.set_default_executor(ThreadPoolExecutor(1))
        r["R18 A, run_in_executor creates the new default worker, A token"] = await request(
            sa, lambda: loop.run_in_executor(None, from_thread, ta), "rid-A"
        )
        r["R19 B, default executor (worker from A's run_in_executor), A token"] = await request(
            sb, lambda: loop.run_in_executor(None, from_thread, ta), "rid-B"
        )
        try:
            import anyio.to_thread

            r["R20 A, anyio.to_thread.run_sync, A token"] = await request(
                sa, lambda: anyio.to_thread.run_sync(from_thread, ta), "rid-A"
            )
            r["R21 B, anyio.to_thread.run_sync (worker reused), A token"] = await request(
                sb, lambda: anyio.to_thread.run_sync(from_thread, ta), "rid-B"
            )
        except ImportError:
            r["R20 anyio"] = "not installed"
        # Adjacent behavior: what threads started in a request see of the contextvars.
        fresh = ThreadPoolExecutor(1)
        r["U1 A, plain thread sees"] = await request(sa, lambda: in_thread(ctx_report), "rid-A")
        r["U2 A, fresh pool worker sees"] = await request(sa, lambda: loop.run_in_executor(fresh, ctx_report), "rid-A")
        r["U2b B, same pool worker sees (worker made in A)"] = await request(
            sb, lambda: loop.run_in_executor(fresh, ctx_report), "rid-B"
        )
        r["U3 A, Timer sees"] = await request(sa, lambda: in_thread(ctx_report, cls=threading.Timer), "rid-A")
        r["U4 A, nested thread sees"] = await request(sa, lambda: in_thread(ctx_report, nested=True), "rid-A")
        r["U5 A, to_thread sees"] = await request(sa, lambda: asyncio.to_thread(ctx_report), "rid-A")
        r["U6 no EventContext at all, plain thread sees"] = await asyncio.create_task(
            (lambda: _bare(in_thread, ctx_report))(), context=contextvars.Context()
        )
    print(json.dumps(r, indent=1))


async def _bare(in_thread, ctx_report):
    USER_VAR.set("rid-bare")
    OTEL_LIKE.set({"trace": "rid-bare"})
    return await in_thread(ctx_report)


asyncio.run(main())
