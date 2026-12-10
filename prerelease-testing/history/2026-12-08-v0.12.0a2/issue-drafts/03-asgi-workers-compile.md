<!-- target: new issue in reflex-dev/reflex; labels: release-train, priority: P2 -->
# Workers started by uvicorn/granian `--workers` each compile into the shared `.web` and `reflex.lock`

## Problem

The sessions and self-hosting docs mention "a backend started another way, such as by an ASGI server with several workers", but give no command for it. The obvious one, `uvicorn --factory --workers 3 app.app:app` (or `granian --interface asgi --factory --workers 3`), makes every worker run the full compile, frontend package install included, into the same `.web` and `reflex.lock` at the same time. `reflex run` avoids this by setting the internal `__REFLEX_SKIP_COMPILE` flag for its own workers. A user who starts the ASGI server directly gets no such guard and no warning.

Observed with uvicorn and 3 workers:

- 0.12.0a2: 1 of 12 starts had a worker die with `FileNotFoundError: [Errno 2] No such file or directory: '.web/app/_document.js'` in `purge_web_pages_dir`, because another worker had deleted it. uvicorn respawned the worker.
- 0.11.0: 1 of 2 starts hit `Failed to read .../reflex.lock/package.json: Expecting value ...`, then `The persisted lockfile is out of sync with the recovered package.json. Delete the [bold].../reflex.lock[/bold] directory and rerun ...` (with the rich markup unrendered), and the worker died.
- Seen once and not reproduced in 15 later starts: the committed `reflex.lock/bun.lock` was truncated to 0 bytes, and one worker slot crash-looped (104 deaths in about 3 minutes).

Not a regression: the race, the message and its unrendered markup are all on 0.11.0.

## Repro (0.12.0a2)

1. In an app directory: `reflex export --frontend-only`.
2. `REFLEX_ENV_MODE=prod REFLEX_REDIS_URL=redis://localhost:6379 REFLEX_SECRET_KEY=<64 hex> uvicorn --factory --workers 3 --port 8000 app.app:app`.
3. Watch the log for 60 s, stop, and repeat a few times. Some starts show a worker traceback.

Scripts (`lockrace.sh`, `restarts_v.sh`) and log excerpts: [deploy_gaps_a2/NOTES.md](https://github.com/reflex-dev/reflex/blob/70a69e60ed2706f03434859a3943afbb94736739/prerelease-testing/runs/2026-12-08-v0.12.0a2/deploy_gaps_a2/NOTES.md), sections 1b and "ISSUES / C".

## Cause

`App.__call__` (`reflex/app.py`, lines 1346 to 1366 at v0.12.0a2) runs `self._compile(...)`, including `install_frontend_packages`, in every worker. `App._should_compile` compiles by default, and only callers that set the internal `REFLEX_SKIP_COMPILE` (read from `__REFLEX_SKIP_COMPILE`) skip it: the `reflex run` prod workers (`reflex/utils/exec.py`), a few CLI commands and `AppHarness`.

## Fix direction

Treat a plain ASGI start as a backend-only run. It needs no frontend output.

- `App.__call__` runs the full frontend compile (memo analysis, writing `.web`, installing frontend packages) only when the framework sets an internal flag asking for it, as the `reflex run` dev backend and its hot reload do. Every other caller, a plain `uvicorn` or `granian` start included, takes the backend-only path that `__REFLEX_SKIP_COMPILE` workers take today.
- That path may still have to evaluate pages to learn which ones create dynamic states, but it never renders or writes them. It already reads `.web/backend/stateful_pages.json` (`_read_stateful_pages_marker` in `reflex/compiler/compiler.py`) and evaluates only the routes listed there. When the marker exists and is empty, no page creates dynamic states, so the worker skips page evaluation and just starts the backend. Without a marker, or without the bundled-library registry a previous compile saves, it evaluates every page without rendering and writes the marker, which is already atomic across workers.
- Don't document `__REFLEX_SKIP_COMPILE`. It is internal and may change. `self-hosting.md` should describe this shape as a backend-only run: start the ASGI server with its own workers and a shared `REFLEX_SECRET_KEY`, and serve the frontend from a `reflex export --frontend-only` build. A compile or export beforehand writes the marker, so the workers start without evaluating pages.
- Render the rich markup in the "persisted lockfile is out of sync" message, or drop it.
