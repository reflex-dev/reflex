# sessions cluster report — reflex 0.12.0a1 (baseline 0.11.0)

CLUSTER: sessions
SUMMARY: The signed-session machinery holds up end-to-end. A token presented without its owning cookie (another browser context, raw socket.io with ?token=, auth token without a cookie, or auth token plus another session's cookie) always gets a new token and fresh state, with no leak in any frame. The token is gone from every URL, log, HTML and DOM. Keys, rotation, the multi-worker generated key and #8061 all behave as documented. Four issues: (S-1) modify_state silently runs as SessionToken.SYSTEM when the request context is lost (webhook thread hop), which fails open; (S-2) a short REFLEX_SECRET_KEY stops startup with a raw traceback; (S-3) two copies of the same app on different ports wipe each other's state on every reload; (S-4) a dev app opened via its LAN address silently loses state on every reload because Chromium drops the __Host- cookie. S-3 and S-4 are documented in the guide but are silent regressions against 0.11.0.
ARTIFACTS: /home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1/sessions/ (NOTES.md has exact commands; apps/, drivers/, evidence/)

TESTS:
- [pass] fresh-profile dev+prod storage/cookie inventory: HttpOnly `__Host-reflex_session_<sha256(app_name)[:12]>` (Path=/, Max-Age=604800, Secure, SameSite=None, Partitioned); LS `reflex:<ws backend>:expires_at` (+theme); SS `reflex:<ws backend>:token`; one POST /_reflex/session per fresh profile (exchange JWT in, client_token out, no-store).
- [pass] token not in socket URL / any URL / raw prerendered HTML / DOM / server log (0.11.0 had it in the socket URL).
- [pass] continuity dev+prod: reload, link nav, back/forward, direct load keep state; new tab, window.open, reopened tab, fresh context are fresh — identical to 0.11.0.
- [pass] token theft enforce (browser contexts B1/B2 with A closed, raw socket.io 4 variants incl. positive control).
- [pass] REFLEX_SESSION_TOKEN_MODE=warn/off: protection off as documented; warn logs DeprecationWarning per call site; off issues no cookie.
- [pass] API route modify_state: SessionAuthorizationError / HTTP 403 without cookie; SYSTEM works; page fetch with own cookie works; guide snippet works; session cookie stripped from app headers.
- [fail] webhook thread hop without SYSTEM modifies state (S-1).
- [pass] prod+Redis keys: same key survives restart, `new,old` rotation survives, new-only resets, no key resets (documented).
- [anomaly] dev restart resets state even with the same key — `reflex run` resets the disk state manager at startup in 0.11.0 too (pre-existing).
- [fail] key < 32 bytes: correct message but raw traceback (S-2).
- [pass] prod+Redis GRANIAN_WORKERS=3 without key: generated key is shared with workers; 15 inc+reload rounds and 6 fresh contexts x3 reloads, 0 flaps, all 3 pids served.
- [pass] two different apps on one host: separate cookies, no state loss.
- [fail] two copies of the same app on different ports: both reset on every reload (S-3); 0.11.0 fine.
- [pass] 127.0.0.1 vs localhost in dev: backend host rewritten, cookie on 127.0.0.1, state kept.
- [fail] dev app via LAN IP with default api_url: cookie rejected (InvalidPrefix), silent state loss per reload (S-4); 0.11.0 fine; api_url=LAN IP workaround works.
- [pass] #8061 proxy not forwarding /_reflex/session: no "Cannot connect" toast, one console line per page load naming the route, events work, background retries with backoff; reload is fresh (documented). Control with forwarding keeps state.
- [anomaly] session_token_max_age=60 / ttl=30 / refresh=10: renewal POST every ~10 s; at max age the open tab's state resets in place with no notice (documented); renewal sometimes doubled after rollover.
- [pass] upgrade path: 0.11 tab survives server swap to 0.12 without error loop, gets new token (state lost once, documented); legacy sessionStorage token handled by new frontend.
- [anomaly] upgrade path: old tab has no cookie after swap, so post-swap work is lost at its reload; legacy `token` key left behind.
- [pass] /_reflex/session endpoint probes (form 403, GET 405, bad JSON 400, untrusted Origin 403, bad exchange 401, unowned Reflex-Client-Token -> new token).
- [pass] HYD-01 f1combo fresh profile: no client-storage defaults written.
- [pass] HYD-02 cvstore fixture dev seed 4: CVSTORE MATCHES cvstore_dev.summary.txt.

REVERIFIED:
- HYD-01: fixed — f1combo prod fresh profile writes no client-storage default; only theme + the new session keys (LS expires_at, SS token) + HttpOnly cookie. The guide does not name the storage keys; changelog does.
- HYD-02: fixed — run_cv.sh new dev seed 4 prints "CVSTORE MATCHES cvstore_dev.summary.txt".
- ENT-16: fixed (reflex side) — client token absent from all URLs (socket URL included), HTML, DOM, server log; only in its own tab's frames.
- DOC-14: fixed/changed — session cookie removed from app-visible request headers (`/api/headers` -> cookie null).

ISSUES:
- S-1 modify_state without session_token silently uses SessionToken.SYSTEM once the request context is lost (medium, new-feature).
- S-2 short REFLEX_SECRET_KEY aborts with raw traceback (low, new-feature).
- S-3 two copies of same app (same app_name) on different localhost ports reset each other on every reload (medium, regression yes, documented).
- S-4 dev app opened via LAN IP (default api_url) silently loses state on every reload; __Host- cookie rejected (medium, regression yes, documented).
(Full repro per issue in NOTES.md "ISSUES".)

NOT_COVERED: uploads 403 / "session expired" upload message (forms_upload cluster); backend started outside `reflex run` (raw granian/uvicorn with several workers, per-worker keys); hidden/background tab renewal timers; cross-site iframe / EmbedPlugin partitioned cookies; prod over plain HTTP on a non-localhost host (same mechanism as S-4, documented); Redis multi-replica across hosts.
