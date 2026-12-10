<!-- target: new issue in reflex-dev/reflex; labels: release-train, priority: P2 -->
# A 0.12 page whose socket reaches a 0.11 backend looks connected but drops every event

## Problem

During a rolling upgrade from 0.11 to 0.12, a 0.12 page whose socket lands on a 0.11 backend looks connected. It shows its initial values, but every event, hydrate included, is dropped, with no connection banner and no console error. Kubernetes' default rolling update leaves both versions behind one balancer for minutes. Tabs left open across a rollback to 0.11 behave the same until they are reloaded.

- With one 0.11.0 and one 0.12.0a2 backend on one Redis behind a round-robin proxy, 10 of 18 page loads were dead (6 of 12 in an independent rerun).
- The 0.11 backend logs `No token provided in connection`, then `Received event ... with no associated token. This may indicate a bug.` for each event.
- A fresh load whose `POST /_reflex/session` lands on 0.11 gets a 404. A production page logs only `Session request failed: 404.`, and a dev page adds a hint that blames the reverse proxy.
- No mix of versions corrupted data, crashed, looped or leaked state between tabs. State written by either version reads back in the other.

The 0.12 upgrade guide (#8125) tells users to upgrade every backend together and to have users reload open tabs after a rollback. This issue is about making the failure visible when that advice is not followed.

## Cause

#8089 moved the client token into the Socket.IO CONNECT auth payload (`bootAuth` in `utils/state.js`). 0.11.0 reads the token only from the `?token=` query parameter and drops every event from a socket that has none. Its state-schema mismatch reload never fires, because an unchanged app's schema hash matches.

## Repro (0.12.0a2 frontend; 0.11.0 and 0.12.0a2 backends)

1. Export the frontend with 0.12: `REFLEX_API_URL=http://localhost:3741 reflex export --frontend-only --no-zip`.
2. Start two backend-only prod instances of the same app on one Redis, with one shared `REFLEX_SECRET_KEY` and `REFLEX_DEPLOY_URL=http://localhost:3741`: reflex 0.11.0 on port 8741 and 0.12 on port 8742.
3. Put a strict round-robin proxy on port 3741 that serves the static export and forwards every backend path to both.
4. Load the page in several fresh browser contexts and click a counter. About half the loads ignore every click.

Driver, proxy and logs: [upgrade_paths_a2/NOTES.md](https://github.com/reflex-dev/reflex/blob/70a69e60ed2706f03434859a3943afbb94736739/prerelease-testing/runs/2026-12-08-v0.12.0a2/upgrade_paths_a2/NOTES.md), section 2 and "ISSUES / I-2".

## Fix direction

- Show the connection banner when a connected socket gets no answer to hydrate within a few seconds, so a dead page does not look connected.
- In the dev hint for a 404 from `/_reflex/session`, mention an older Reflex backend as a possible cause next to the proxy.
- Related: #5394 (frontend/backend version conflict detection). Also related: re-upgrading to 0.12 within `redis_token_expiration` of a rollback, with the store kept, brings back each open tab's pre-rollback state. Clearing the store at rollback, as the guide says, avoids it.
