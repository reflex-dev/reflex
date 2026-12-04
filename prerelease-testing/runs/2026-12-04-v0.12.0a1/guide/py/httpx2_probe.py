import os, sys
import httpx2 as httpx
names = ["get","post","AsyncClient","Client","Timeout","HTTPStatusError","RequestError","ConnectError","Response","Request","Limits","HTTPError","TimeoutException","codes","URL","Headers","AsyncHTTPTransport","MockTransport"]
print("missing names:", [n for n in names if not hasattr(httpx, n)])
try:
    r = httpx.get("https://pypi.org/simple/reflex/", headers={"Accept": "application/vnd.pypi.simple.v1+json"}, timeout=20)
    print("pypi via proxy:", r.status_code)
except Exception as e:
    print("pypi via proxy FAILED:", type(e).__name__, str(e)[:200])
