"""R3: does the lock subscriber restart or reconnect in place across a Redis restart? Counts calls of
_enable_keyspace_notifications and of _subscribe_lock_updates on one manager. env: PORT, GAP."""
import asyncio, os, subprocess, time
PORT = int(os.environ.get("PORT", "6391")); GAP = float(os.environ.get("GAP", "1"))
os.environ["SM"] = "redis"; os.environ["QA_REDIS_URL"] = f"redis://127.0.0.1:{PORT}"
import h  # noqa
import reflex as rx
from reflex.istate.manager.redis import StateManagerRedis
from reflex.utils import prerequisites
import importlib.metadata as md

def start_redis():
    p = subprocess.Popen(["redis-server", "--port", str(PORT), "--bind", "127.0.0.1", "--save", "", "--appendonly", "no"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(50):
        if subprocess.run(["redis-cli", "-p", str(PORT), "ping"], capture_output=True, text=True).stdout.strip() == "PONG": return p
        time.sleep(0.1)
def cfg():
    return subprocess.run(["redis-cli", "-p", str(PORT), "config", "get", "notify-keyspace-events"], capture_output=True, text=True).stdout.split()[1:] or [""]
def clients():
    out = subprocess.run(["redis-cli", "-p", str(PORT), "pubsub", "numpat"], capture_output=True, text=True).stdout.strip()
    return out

async def main():
    rp = start_redis()
    m = StateManagerRedis(redis=prerequisites.get_redis())
    calls = {"enable": 0, "subscribe": 0}
    oe, osub = m._enable_keyspace_notifications, m._subscribe_lock_updates
    async def e():
        calls["enable"] += 1; return await oe()
    async def s():
        calls["subscribe"] += 1; return await osub()
    m._enable_keyspace_notifications = e; m._subscribe_lock_updates = s
    await m._ensure_lock_task_subscribed()
    print(f"reflex {md.version('reflex')} GAP={GAP}: before: {calls} cfg={cfg()} numpat={clients()} subscribed={m._lock_updates_subscribed.is_set()}")
    rp.kill(); rp.wait(); await asyncio.sleep(GAP); rp = start_redis()
    for t in (2, 8, 15):
        await asyncio.sleep(t if t == 2 else t - (2 if t == 8 else 8))
        task = m._lock_task
        print(f"   +{t}s after restart: {calls} cfg={cfg()} numpat={clients()} subscribed={m._lock_updates_subscribed.is_set()} lock_task_done={task.done() if task else None}")
    rp.kill(); rp.wait(); os._exit(0)
asyncio.run(main())
