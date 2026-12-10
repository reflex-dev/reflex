"""Clock skew between issuer and verifier: is a credential issued N seconds ahead of the verifier accepted?"""
import logging, time
from unittest import mock
from reflex_base.session import SessionTokenManager
import reflex_base, importlib.metadata as md
logs = []
class H(logging.Handler):
    def emit(self, r): logs.append(r.getMessage())
logging.getLogger().addHandler(H()); logging.getLogger().setLevel(logging.WARNING)
for name in ("reflex", "reflex_base"):
    lg = logging.getLogger(name); lg.addHandler(H()); lg.propagate = False
real = time.time
def at(offset):
    return mock.patch("time.time", lambda: real() + offset)
key = (b"k" * 40,)
verifier = SessionTokenManager("skewapp", secrets=key)
print("reflex-base", md.version("reflex-base"))
for ahead in (1, 30, 59, 61, 120):
    issuer = SessionTokenManager("skewapp", secrets=key)
    with at(ahead):
        s = issuer.create()
        cookie = issuer.encode(s); exch = issuer.encode(s, exchange=True)
    print(f"issuer {ahead:4d}s ahead: cookie {'ok' if verifier.decode(cookie) else 'REJECTED':8} exchange {'ok' if verifier.decode(exch, exchange=True) else 'REJECTED'}")
for behind in (30, 61, 300):
    issuer = SessionTokenManager("skewapp", secrets=key)
    with at(-behind):
        s = issuer.create(); exch = issuer.encode(s, exchange=True)
    print(f"issuer {behind:4d}s behind: exchange {'ok' if verifier.decode(exch, exchange=True) else 'REJECTED'}")
print(f"warnings logged: {len(logs)}")
for m in logs: print("  ", m)
