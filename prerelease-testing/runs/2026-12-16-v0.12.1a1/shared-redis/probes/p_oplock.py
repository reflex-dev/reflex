"""#8105: oplock lease cancellation on contention for a token ident containing ':'.

Two StateManagerRedis instances (= two workers) on one Redis. Manager 1 modifies token T and keeps
its oplock lease (REFLEX_OPLOCK_HOLD_TIME). Manager 2 then modifies T; measure how long it waits.
Expected with the fix: ~ms for any ident; before: the full hold time when the ident has ':'.
env: QA_REDIS_URL, HOLD (s, default 4)
"""
import asyncio, os, sys, time
HOLD = float(os.environ.get("HOLD", "4"))
os.environ["SM"] = "redis"
os.environ["REFLEX_OPLOCK_ENABLED"] = "true"
os.environ["REFLEX_OPLOCK_HOLD_TIME"] = str(HOLD)
os.environ.setdefault("REFLEX_REDIS_LOCK_EXPIRATION", "10000")
import h  # noqa: sets REFLEX_REDIS_URL
import reflex as rx
from reflex.istate.manager.redis import StateManagerRedis
from reflex.utils import prerequisites
import importlib.metadata as md


class S(rx.State):
    n: int = 0


def mgr():
    return StateManagerRedis(redis=prerequisites.get_redis())


async def trial(ident):
    m1, m2 = mgr(), mgr()
    tok = rx.BaseStateToken(ident=ident, cls=S)
    try:
        assert m1._oplock_enabled, "oplock not enabled"
        # the first event of a fresh manager goes leaseless until its keyspace subscriber is up
        await m1._ensure_lock_task_subscribed(); await m2._ensure_lock_task_subscribed()
        async with m1.modify_state(tok) as root:
            (await root.get_state(S)).n += 1
        lease = await m1._get_local_lease(tok.lock_key)
        if os.environ.get("DBG"): print("hold_ms", m1.oplock_hold_time_ms, "leases", dict(m1._local_leases), "redis lock", await m1.redis.get(m1._lock_key(tok)), flush=True)
        t0 = time.monotonic()
        async with m2.modify_state(tok) as root:
            waited = time.monotonic() - t0
            (await root.get_state(S)).n += 1
        # an unlocked get_state can read redis before m2's lease flushed; read under m1's lock (contends, m2 flushes)
        root = await m2.get_state(tok)
        n_unlocked = (await root.get_state(S)).n
        t1 = time.monotonic()
        async with m1.modify_state(tok) as root:
            n = (await root.get_state(S)).n
            back = time.monotonic() - t1
        print(f"reflex {md.version('reflex')} ident={ident!r:28} m1 lease after write={'yes' if lease else 'no'}  m2 waited {waited:.3f}s (hold {HOLD}s)  n_locked={n} (expect 2, m1 re-acquire {back:.3f}s) n_unlocked_read={n_unlocked}", flush=True)
        return waited
    finally:
        await m1.close(); await m2.close()


async def main():
    for ident in ["plainident123", "user:42", "tenant:a:b:c", "x" * 8 + ":" + "y" * 8]:
        try:
            await asyncio.wait_for(trial(ident), HOLD * 4 + 15)
        except Exception as e:
            print(f"ident={ident!r} EXC {type(e).__name__}: {e}", flush=True)
    os._exit(0)

asyncio.run(main())
