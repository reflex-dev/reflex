# Proposal: keep browser sessions working on plain-HTTP hosts (server side)

## Problem (reproduced on 0.12.0a1, `guide/NOTES.md`; sessions cluster S-4)

`SessionMiddleware` decides cookie security once, at startup, from `api_url` (`reflex/session_middleware.py`
`_secure_cookie`, used at :136 and :347). In prod, or in dev with the default `api_url=http://localhost:…`, it always
issues `__Host-reflex_session_<hash>; SameSite=None; Secure; Partitioned`. The frontend rewrites a localhost `api_url` to
the page's host (`getBackendURL`), so a browser on `http://<LAN IP or hostname>` calls the backend over plain HTTP. The
browser then drops the `Secure` cookie silently: `/_reflex/session` answers 200, nothing is stored, every reload starts
fresh, and every `rx.upload` gets 403. A startup check cannot catch this, because `api_url` usually stays localhost.

## Mechanism

1. **Decide per request.** Make the decision in `/_reflex/session`, and anywhere else that builds the `Set-Cookie`:
   - The transport is **insecure** when the request's `Origin` is `http://` on a non-loopback host **and** the effective
     request scheme is not https. The effective scheme is the trusted `X-Forwarded-Proto` through `trusted_proxy_hops`,
     as `_origin_matches_request` / `_SocketOriginCheck` already read it, and otherwise the ASGI scheme.
   - Requiring both keeps an HTTPS site behind a TLS proxy that drops `X-Forwarded-Proto` on `Secure`: its `Origin` is
     https. An https page cannot fetch a plain-http backend anyway, because of mixed content.
   - On an insecure transport, send `reflex_session_<hash>=…; Path=/; Max-Age=…; HttpOnly; SameSite=Lax` (no
     `__Host-`, `Secure` or `Partitioned`). Dev already sends exactly this for a non-loopback `api_url`. The sessions
     cluster confirmed that Chromium stores it and sends it on the socket and on uploads (S-4 workaround). Otherwise
     keep today's cookie.
2. **Read the cookie by transport.** In `SessionMiddleware.__call__` (cookie parsing around :160–178), accept the
   plain-named cookie only on insecure-transport requests. On a secure request, read only `__Host-…`, so a cookie
   tossed over http cannot fixate an HTTPS session.
3. **Diagnose at runtime.** The first time a non-Secure cookie goes to an origin, log one server warning, for example:
   "Issued a non-Secure session cookie to http://192.0.2.2:3053 because the page is served over plain HTTP. Serve the
   app over HTTPS for Secure session cookies." Operators then see it when it actually happens.

Side effect: this also fixes a dev app opened by LAN IP with the default `api_url` (sessions S-4), since the decision
no longer depends on `api_url`.

## Security

On a plain-HTTP origin a `Secure` cookie cannot exist, so the choice is between today's outcome (no cookie: state lost
on every reload, uploads 403) and an HttpOnly non-Secure cookie. The non-Secure cookie keeps what enforcement is for:
a client token leaked through a URL, log or scanner still grants nothing without the cookie, and XSS still cannot read
the cookie. A network attacker on plain HTTP already sees the websocket frames, state and token, so the missing
`Secure` flag adds no exposure there.

## Decisions for a maintainer

- Default `auto` (as above), or opt-in through a config knob such as `session_cookie_on_http: "auto" | "never"`.
  `never` would keep today's behavior for teams that want plain HTTP to fail closed.
- Optional complement for other drop causes (privacy settings, third-party cookie blocking): the client already keeps a
  `…:expires_at` hint in localStorage after an exchange. It could send `session_expected: true` in the CONNECT auth
  payload. A handshake with the hint but no cookie means the browser discarded the cookie, so the server logs once and
  tells the client to log one console error naming the cause. This needs a small `state.js` change.
