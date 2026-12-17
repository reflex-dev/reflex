# shared-redis (Opus high) — #8224 113/113 all managers, 0 leaks (prev 81/113 + leak); #8105, #8085 fixed w/ controls; #8138 rides 2 s outage. STATE-46/47/48, EVT-04, SESS-05 still fixed.
- R1 (low, REGRESSION, trivial): AuthenticationError/AuthorizationError subclass redis ConnectionError → retried ~5 s, contrary to changelog.
- R2 (low): during outage each event fails after ~9.5 s: _lock's except path calls _release_lock which retries a second full budget; chained error masks original.
- R3 (medium, pre-existing): after Redis restart notify-keyspace-events never re-enabled (_redis_notify_keyspace_events_enabled cached) → 1 s polling; with oplock full hold wait.
- fixture note: state_managers/run.sh needs PYTHONUNBUFFERED=1.
- R1 fix: PR #8327 (head b04d57dc3), FailFastRetry subclasses in reflex/utils/redis_retry.py; follow-up: consider making module private (_redis_retry) per CLAUDE.md public-API caution.
