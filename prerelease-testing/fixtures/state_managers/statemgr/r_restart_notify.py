"""1210/F-017: lock contention latency across a Redis restart (two StateManagerRedis = two workers).

m1 holds the lock of token T for HOLD_LOCK s; m2 asks 0.1 s later; we measure m2's wait.
Then Redis (owned by this probe, PORT, default 8913, no persistence) is killed -9 and restarted after GAP s;
measure again, and print CONFIG GET notify-keyspace-events.
env: OPLOCK=0|1, GAP (s), PORT
"""
import asyncio, os, subprocess, sys, time
PORT = int(os.environ.get("PORT", "8913"))
GAP = float(os.environ.get("GAP", "1"))
OPLOCK = os.environ.get("OPLOCK", "0") == "1"
HOLD_LOCK = 1.0
os.environ["SM"] = "redis"
os.environ["QA_REDIS_URL"] = f"redis://127.0.0.1:{PORT}"
if OPLOCK:
    os.environ["REFLEX_OPLOCK_ENABLED"] = "true"
    os.environ["REFLEX_OPLOCK_HOLD_TIME"] = "4"
import h  # noqa
import reflex as rx
from reflex.istate.manager.redis import StateManagerRedis
from reflex.utils import prerequisites
import importlib.metadata as md

def start_redis():
    p = subprocess.Popen(["redis-server", "--port", str(PORT), "--bind", "127.0.0.1", "--save", "", "--appendonly", "no"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(50):
        if subprocess.run(["redis-cli", "-p", str(PORT), "ping"], capture_output=True, text=True).stdout.strip() == "PONG":
            return p
        time.sleep(0.1)
    raise RuntimeError("redis did not start")

def cfg():
    return subprocess.run(["redis-cli", "-p", str(PORT), "config", "get", "notify-keyspace-events"], capture_output=True, text=True).stdout.split()[1:] or ["?"]

class S(rx.State):
    n: int = 0

async def contend(m1, m2, ident):
    tok = rx.BaseStateToken(ident=ident, cls=S)
    if OPLOCK:  # give m1 a lease first
        async with m1.modify_state(tok) as root:
            (await root.get_state(S)).n += 1
    async def holder():
        async with m1.modify_state(tok) as root:
            (await root.get_state(S)).n += 1
            await asyncio.sleep(HOLD_LOCK)
    async def waiter():
        await asyncio.sleep(0.1)
        t0 = time.monotonic()
        async with m2.modify_state(tok) as root:
            w = time.monotonic() - t0
            (await root.get_state(S)).n += 1
        return w
    _, w = await asyncio.gather(holder(), waiter())
    return w

async def main():
    rp = start_redis()
    m1 = StateManagerRedis(redis=prerequisites.get_redis()); m2 = StateManagerRedis(redis=prerequisites.get_redis())
    await m1._ensure_lock_task_subscribed(); await m2._ensure_lock_task_subscribed()
    tag = f"reflex {md.version('reflex')} oplock={OPLOCK}"
    for i in range(2):
        w = await contend(m1, m2, f"before{i}")
        print(f"{tag} BEFORE restart: m2 waited {w:.3f}s (holder keeps lock {HOLD_LOCK}s from t=0, m2 asks at t=0.1 -> ideal ~0.9s)  notify-keyspace-events={cfg()}", flush=True)
    rp.kill(); rp.wait()
    t_kill = time.monotonic()
    await asyncio.sleep(GAP)
    rp = start_redis()
    print(f"{tag} redis killed -9 and restarted after {time.monotonic()-t_kill:.1f}s; notify-keyspace-events right after restart={cfg()}", flush=True)
    await asyncio.sleep(2)
    for i in range(4):
        t0 = time.monotonic()
        try:
            w = await asyncio.wait_for(contend(m1, m2, f"after{i}"), 30)
            print(f"{tag} AFTER restart #{i}: m2 waited {w:.3f}s  notify-keyspace-events={cfg()}", flush=True)
        except Exception as e:
            print(f"{tag} AFTER restart #{i}: EXC {type(e).__name__}: {str(e)[:200]} after {time.monotonic()-t0:.1f}s notify-keyspace-events={cfg()}", flush=True)
    rp.kill(); rp.wait()
    os._exit(0)

asyncio.run(main())
