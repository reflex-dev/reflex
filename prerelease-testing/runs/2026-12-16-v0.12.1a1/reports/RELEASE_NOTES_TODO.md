# Changelog handling for the final (release-from-prerelease reuses alpha sections verbatim via collapse_prereleases)
Fragments already materialized into the v0.12.1a1 sections on r/pre-2026.12.16-49950470818 are NOT re-read from main. PRs that edit/delete those fragments on main:
- #8328 deletes packages/reflex-components-radix/news/+dialog-close-untyped-submit.breaking.md (and adds a deprecation fragment) → hand-remove the "Breaking Changes" entry from the radix CHANGELOG v0.12.1a1 section on the train branch.
- #8326 edits packages/reflex-components-sonner/news/+toast-above-dialog.bugfix.md (now: "keeps the accent and gray colors, radius, scaling and light or dark appearance of the nearest enclosing theme", plus the parent-styles caveat) → hand-edit the sonner CHANGELOG v0.12.1a1 entry to match.
- #8327 no longer rewords #8138's redis fragment; it adds a new `+redis-auth-fail-fast.bugfix.md`. No hand edit.
- #8330 leaves `+otel-api-floor.breaking.md` unchanged and adds `+sdk-upgrade.docs.md`. Optional: hand-edit the otel v0.2.2a1 breaking entry to point at the SDK upgrade guidance.
- #8331 (postcss 8.5.35) and #8329 (floors) add/touch only new fragments or pyproject. No hand edit.
- Merging main into the train branch will hit modify/delete conflicts on edited fragments (deleted by materialization, modified on main): resolve by deleting the fragment and editing the CHANGELOG section instead.
- Add a migration sentence for StringVar.replace regex $1/$& (vars-compiler V1).
- PKG-05: fixed by #8329 (reflex floors on radix/sonner/dataeditor/plotly → train .dev0). Release base + the 4 leaves before core/reflex.
- V1 (StringVar.replace) should be listed under Breaking Changes, not only Bug Fixes, with this sentence: "`StringVar.replace` now inserts its replacement literally, so `$1`, `$&` and other `$` patterns are no longer expanded, even with a regex search value; to keep JavaScript's substitution patterns, write the call as a raw Var, e.g. `rx.Var(f"{State.text}.replace(/(\w+)@(\w+)/g, '$2 at $1')").to(str)`, or compute the value in a backend computed var with `re.sub`." (raw-Var workaround verified on 0.12.1a1)
- #8332 (enable_state message) and #8333 (hosting-cli scan skips .db) add new fragments only.
- E2 (runtime validator): extend the #8252 entry (root CHANGELOG v0.12.1a1 section, hand-edit) with: "With Redis, an event kept open past `redis_lock_expiration` (for example by a task that never leaves `async with self`) fails with `LockExpiredError` and its changes are not stored."
- R3 (optional docs): recommend setting `notify-keyspace-events` in the Redis server config, since the runtime `CONFIG SET` is lost on a Redis restart.
- FINDING-014: #8339 adds its own fragment (warning for back-to-back `async with self` blocks). Optionally also mention in the #8252 entry: await something between back-to-back blocks, or use a background event.
