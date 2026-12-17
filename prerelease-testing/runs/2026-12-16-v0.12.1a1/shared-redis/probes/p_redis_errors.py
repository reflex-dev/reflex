"""#8138: how long each redis client takes to raise per error class (refused, auth, WRONGTYPE, READONLY-like)."""
import asyncio, os, time, subprocess
import reflex as rx
assert "/envs/" in rx.__file__
import importlib.metadata as md
from reflex.utils import prerequisites

PW_PORT = 8197
def run(url, label, cmd="ping"):
    os.environ["REFLEX_REDIS_URL"] = url
    from reflex_base.config import get_config
    get_config(reload=True)
    for kind in ("sync", "async"):
        t0 = time.monotonic()
        try:
            if kind == "sync":
                c = prerequisites.get_redis_sync()
                r = c.ping() if cmd == "ping" else c.get("wt")
            else:
                async def go():
                    c = prerequisites.get_redis()
                    try:
                        return await (c.ping() if cmd == "ping" else c.get("wt"))
                    finally:
                        await c.aclose()
                r = asyncio.run(go())
            out = f"ok {r!r}"
        except Exception as e:
            out = f"{type(e).__module__}.{type(e).__name__}: {str(e)[:90]}"
        print(f"reflex {md.version('reflex')} {label:22} {kind:5} {time.monotonic()-t0:6.2f}s  {out}", flush=True)

run("redis://127.0.0.1:8196", "refused (nothing on port)")
run(f"redis://:wrongpw@127.0.0.1:{PW_PORT}", "wrong password")
run(f"redis://127.0.0.1:{PW_PORT}", "no password (NOAUTH)")
run(f"redis://:rightpw@127.0.0.1:{PW_PORT}", "WRONGTYPE on GET", cmd="get")
