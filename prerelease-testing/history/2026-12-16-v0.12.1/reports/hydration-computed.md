# hydration-computed (Opus high) — #8011, #8269 (+perf 30x), #8029 pass; HYD-01/02/08/09 fixed with positive controls.
- H1 (low, pre-existing behavior): only the first raising computed var reported per hydration.
- H2 (low, not regression): client-side nav to route whose cvar raises leaves is_hydrated false, previous page data.
- note: on_load of the original page now runs before redirect target's (intended).
