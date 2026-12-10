<!-- target: new issue in reflex-dev/reflex; labels: release-train, priority: P3 -->
# The dev `REFLEX_SECRET_KEY is not set` warning names `reflex run` and says nothing about workers rejecting each other's sessions

## Problem

When `REFLEX_SECRET_KEY` is unset and `REFLEX_ENV_MODE` is not `prod`, every backend process logs:

```
REFLEX_SECRET_KEY is not set; browser sessions reset when `reflex run` restarts.
```

A backend started outside the CLI, such as `granian --interface asgi --factory --workers 3 app.app:app`, logs this once per worker. It names `reflex run`, which was never used, and doesn't say that each worker generated its own key, which is why the workers reject each other's sessions and state resets whenever a request reaches another worker. The prod wording already says it ("servers that do not share this key reject each other's sessions").

#8166 fixed the browser side of the same setup: a 401 from the session endpoint now hints at different `REFLEX_SECRET_KEY` values on a dev page, and each worker logs `Unrecognized session signing key`. Only the startup warning is left.

## Repro (0.12.0a2)

1. `granian --interface asgi --factory --workers 3 --port 8461 app.app:app`, with no `REFLEX_SECRET_KEY` and no `REFLEX_ENV_MODE`.
2. Open the app (for example through a proxy that serves the static export) and reload a few times. State resets on some reloads, and each worker logs the warning above.

Details: [deploy_gaps_a2/NOTES.md](https://github.com/reflex-dev/reflex/blob/70a69e60ed2706f03434859a3943afbb94736739/prerelease-testing/runs/2026-12-08-v0.12.0a2/deploy_gaps_a2/NOTES.md), section 1.

## Fix direction

Reword the dev branch of the warning in `reflex_base/session.py` so it fits any launcher: "REFLEX_SECRET_KEY is not set, so Reflex generated a temporary key: browser sessions reset when the backend restarts, and backend processes that do not share the key reject each other's sessions."
