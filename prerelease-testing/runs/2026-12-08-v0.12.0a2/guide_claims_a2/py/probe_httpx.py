"""HTTPX2 claim: run with -I from a neutral dir in a stock-pip a2 venv."""
import importlib, os, ssl
import reflex
assert "/a2/envs/guide_claims_a2-pipstock/" in reflex.__file__, reflex.__file__
for mod in ("httpx", "certifi", "httpcore", "sniffio", "httpx2", "httpcore2"):
    try:
        m = importlib.import_module(mod)
        print(f"import {mod}: OK {getattr(m, '__version__', '')}")
    except Exception as e:
        print(f"import {mod}: {type(e).__name__}: {e}")
import httpx2 as httpx
print("names:", [n for n in ("Client", "AsyncClient", "get", "post", "Response", "Request", "HTTPError", "HTTPStatusError", "TimeoutException", "ConnectError", "Timeout", "Limits", "MockTransport") if not hasattr(httpx, n)] or "all present")
print("SSL_CERT_FILE =", os.environ.get("SSL_CERT_FILE"))
try:
    r = httpx.get("https://pypi.org/simple/reflex/", headers={"Accept": "application/vnd.pypi.simple.v1+json"}, timeout=20)
    print("GET pypi:", r.status_code, r.headers.get("content-type"), "proxy env:", bool(os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")))
except Exception as e:
    print("GET pypi:", type(e).__name__, str(e)[:300])
