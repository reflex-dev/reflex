# db-harness-breaking (Opus medium) — #7874/#7891/#8268/#7780/#8292 pass vs prev; path_ops.ln is the only public-API removal (351 modules diffed); 0 downstream callers in 27 wheels; 0.12.0 ln was inverted/broken anyway. PKG-08/09 fixed.
- D1 (low, not regression): app with 0.12.0-written env.py still gets bare AttributeError traceback from makemigrations, no hint that env.py is stale.
- D2 (low, not regression): #7874 duplicate-table error printed with ~35-line traceback (report_failure trims only for custom env.py).
- anomaly: same models file imported via two module paths now raises (prev deduped silently).
- path_ops.ln breaking: impact ~zero; maintainer may keep as-is.
