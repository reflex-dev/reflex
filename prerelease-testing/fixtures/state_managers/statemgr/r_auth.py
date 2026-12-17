"""1210/F-007 (#8327): time for reflex's redis clients (get_redis_sync / get_redis) to raise, per error class.
Needs a password Redis on PW_PORT (default 8912; requirepass rightpw; ACL users: 'offuser' disabled, 'noperm' with
-@all; `wt` a list), which run_redis_events.sh starts. Nothing may listen on REFUSED_PORT (default 8914)."""
import asyncio, os, time
import reflex as rx
assert f"/envs/{os.environ.get('EXPECT_VENV', '')}/".replace('//', '/') in rx.__file__, rx.__file__
import importlib.metadata as md
from reflex.utils import prerequisites

PW_PORT = int(os.environ.get("PW_PORT", "8912"))
REFUSED_PORT = int(os.environ.get("REFUSED_PORT", "8914"))


def run(url, label, cmd="ping", patch=None):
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
        print(f"reflex {md.version('reflex')} {label:28} {kind:5} {time.monotonic()-t0:6.2f}s  {out}", flush=True)


run(f"redis://127.0.0.1:{REFUSED_PORT}", "refused (nothing on port)")
run(f"redis://:wrongpw@127.0.0.1:{PW_PORT}", "wrong password")
run(f"redis://127.0.0.1:{PW_PORT}", "no password (NOAUTH)")
run(f"redis://nosuchuser:x@127.0.0.1:{PW_PORT}", "unknown ACL user")
run(f"redis://offuser:offpw@127.0.0.1:{PW_PORT}", "disabled ACL user")
run(f"redis://noperm:nopw@127.0.0.1:{PW_PORT}", "ACL user w/o perms (NOPERM)")
run(f"redis://:rightpw@127.0.0.1:{PW_PORT}", "right pw, WRONGTYPE on GET", cmd="get")
# AuthorizationError: plain redis-server never sends it (redis-py raises it only from the OCSP check), so inject it
# at the socket-connect step that redis-py wraps in the client's Retry (Connection._connect), and go through reflex's
# own clients and retry policy.
import redis.connection as sc, redis.asyncio.connection as ac
from redis.exceptions import AuthorizationError
def _raise(*a, **k):
    raise AuthorizationError("injected AuthorizationError at _connect")
async def _araise(*a, **k):
    raise AuthorizationError("injected AuthorizationError at _connect")
sc.Connection._connect = _raise
ac.Connection._connect = _araise
run(f"redis://:rightpw@127.0.0.1:{PW_PORT}", "INJECTED AuthorizationError")
