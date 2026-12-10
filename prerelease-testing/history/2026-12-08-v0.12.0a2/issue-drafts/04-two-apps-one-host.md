<!-- target: new issue in reflex-dev/reflex; labels: release-train, priority: P2 -->
# Two copies of one app on one host reset each other's state on every reload when their keys differ

## Problem

Two copies of the same app (the same `app_name`) running on different ports of one host share one session cookie, because browsers do not scope cookies by port. When the copies sign with different keys, each one rejects the other's cookie and issues a new session, so every reload of either app starts with fresh state. Different keys are the default without `REFLEX_SECRET_KEY`: each `reflex run` generates its own. Two git worktrees of one app, or dev and prod of one app on one machine, hit this.

- 0.12.0a1, prod and dev: every round gives `app1 count=0 (want 3)  app2 count=0 (want 5)`, with one shared cookie `__Host-reflex_session_4327e90fea3a`. Each server logs `Unrecognized session signing key...` once. Before #8166 the browser console showed nothing, and #8166's new key hint on dev pages was not re-tested here.
- 0.11.0 keeps 3 and 5 in every round, so this is a regression.
- One shared `REFLEX_SECRET_KEY`, or different `app_name` values, avoids it. The sessions guide says "Apps on the same host must have different `app_name` values, because cookies are not scoped by port", but nothing tells a user who missed that line why their state keeps resetting.

## Repro (0.12.0a1)

1. Make two copies of one app (same `app_name`).
2. Start each in prod without `REFLEX_SECRET_KEY`: one on port 3142, one on port 3148 (`REFLEX_API_URL=http://localhost:<port>`, `GRANIAN_WORKERS=1`).
3. In one browser, bump a counter in app 1, then in app 2, then reload both. Both counters are back at 0.

Driver (`d7_two_apps.py`) and verification logs: [sessions/NOTES.md](https://github.com/reflex-dev/reflex/blob/70a69e60ed2706f03434859a3943afbb94736739/prerelease-testing/runs/2026-12-04-v0.12.0a1/sessions/NOTES.md), "ISSUES / S-3".

## Cause

The session cookie name comes only from `sha256(app_name)[:12]` (`reflex_base/session.py`, around line 295), and the `__Host-` prefix forbids Domain or port scoping. `SessionTokenManager.decode` rejects the other copy's key id, so each reload issues a new session.

## Fix direction (needs a decision)

- Keep the design and make the failure visible: on a dev page, log a console hint when the session cookie was signed by a key this backend does not know ("another app with the same app_name may be running on this host, or backends use different keys").
- Or mix the backend origin (or port) into the cookie name so the copies stop colliding. This changes the cookie name for every existing deployment, so every user's session resets once on upgrade.
