<!-- target: new issue in reflex-dev/reflex; labels: release-train, priority: P3 -->
# A `REFLEX_SECRET_KEY` shorter than 32 bytes stops `reflex run` with a raw traceback

## Problem

With a key shorter than 32 bytes, `reflex run` exits 1 after a 25 to 30 line traceback through click, `reflex/reflex.py` (`run` -> `_run`) and `reflex_base/session.py` (`ensure_secret_key`), ending in:

```
ValueError: REFLEX_SECRET_KEY keys must each be at least 32 bytes
```

The message is right and the run stops, as the changelog promises, but `_run` reports its other configuration errors (for example prod with different frontend and backend ports) as a one-line console error and exit 1. A key ring with one short entry (`REFLEX_SECRET_KEY=<64 hex>,short`) does the same, in dev and prod.

## Repro (0.12.0a2)

```
REFLEX_SECRET_KEY=short-key-31-bytes-xxxxxxxxxxxx reflex run --env prod
```

Evidence: [sessions_a2/NOTES.md](https://github.com/reflex-dev/reflex/blob/70a69e60ed2706f03434859a3943afbb94736739/prerelease-testing/runs/2026-12-08-v0.12.0a2/sessions_a2/NOTES.md), "FINDING-009".

## Fix direction

In `_run`, catch the `ValueError` from `ensure_secret_key()` and report it like the other configuration errors: `console.error(...)` with the message and how to generate a key (`python -c "import secrets; print(secrets.token_hex(32))"`), then `raise click.exceptions.Exit(1)`. Add a unit test that asserts the exact console output and exit code.
