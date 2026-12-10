<!-- target: new issue in reflex-dev/reflex; labels: release-train, priority: P3 -->
# A forged `http://` Origin logs the plain-HTTP session warning on an HTTPS deployment and uses it up

## Problem

`SessionMiddleware` logs, once per worker, "Session cookies for the page at '...' are not Secure, because the page is served over plain HTTP ...". It decides that a page is plain HTTP from the request's `Origin` header alone (`http_page = origin.startswith("http://")` in `reflex/session_middleware.py`), without the request's scheme or a trusted `X-Forwarded-Proto`.

So on an HTTPS-only deployment, any client can send `Origin: http://attacker.invalid`. It gets the plain cookie as well as the `__Host-` one, and the backend logs the warning for `http://attacker.invalid`. Because the warning is logged once per worker, a later genuine plain-HTTP page on that worker is never reported. There is no privilege gain: the client only gets its own session, and the logged origin is quoted and clipped to 200 characters.

## Repro (0.12.0a2)

Behind a TLS-terminating proxy that sends `X-Forwarded-Proto: https`, with `trusted_proxy_hops=1`:

```
curl -sk -X POST https://<host>/_reflex/session -H 'Content-Type: application/json' -H 'Origin: http://attacker.invalid' -d '{}' -D -
```

The response sets both cookies, and the backend logs the warning for `http://attacker.invalid`. With `Origin: https://<host>`, only the `__Host-` cookie is set.

Details: [sessions_a2/NOTES.md](https://github.com/reflex-dev/reflex/blob/70a69e60ed2706f03434859a3943afbb94736739/prerelease-testing/runs/2026-12-08-v0.12.0a2/sessions_a2/NOTES.md), "VERIFICATION / ISSUE 2".

## Fix direction

Treat the page as plain HTTP only when the request itself is not HTTPS: the request scheme is `http` and no trusted `X-Forwarded-Proto` says `https`. Since #8186, `session_middleware.py` already reads the trusted forwarded proto (`_trusted_forwarded_value`) for its origin check, so the warning can reuse it.
