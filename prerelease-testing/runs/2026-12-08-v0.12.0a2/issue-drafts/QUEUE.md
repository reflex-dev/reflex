# Post-release issue queue (0.12.0a2 drafts, triaged 2026-12-08 20:20 UTC)

Every filed item gets `release-train` plus a priority label. reflex has `priority: P0..P3`; reflex-enterprise has
`release-train` but no priority labels; xy has neither (ask before creating). Status: pending / filed #N / skipped.

| # | draft | repo | action | proposed | status |
|---|---|---|---|---|---|
| 1 | 1 (F-024) worker death / reload gives a new token | reflex | comment on #6345 (P1) | as is | posted (issuecomment-7530807597) |
| 2 | 30 (F-038/040) 0.12 page on a 0.11 backend drops events silently | reflex | new | P2 | skipped (Masen: one-time upgrade issue) |
| 3 | 2 (F-025) ASGI --workers each compile into shared .web | reflex | new | P2 | filed #8189 |
| 4 | 8 (a1 F-005) two apps on one host reset each other's sessions | reflex | new | P2 | skipped (Masen: no complex fix wanted) |
| 5 | 9 (a1 F-007) blocked localStorage -> Application Error | reflex | new | P2 | filed #8190 |
| 6 | 4 (F-026) dev LAN api_url, page at localhost | reflex | new | P3 | filed #8191 |
| 7 | 11 (a1 F-013) >1 MB event payload dropped silently | reflex | new | P2 | filed #8192 |
| 8 | 27 + rest of 31 (F-036, F-039) proxy/session docs gaps | reflex | new | P2 | filed #8193 |
| 9 | 28 + 29 changelog wording before the final | reflex | new (or a PR) | P2 | PR #8194 (merged) instead of an issue |
| 10 | 5 (F-027) plain-HTTP cross-site iframe, upload 403 says reload | reflex | new | P3 | filed #8196 |
| 11 | 6 (F-028) forged http Origin uses up the plain-HTTP warning | reflex | new | P3 | PR #8197 instead of an issue (merged 2b592d2c0) |
| 12 | 7 (F-029, narrowed by #8166) dev key warning names reflex run | reflex | new | P3 | filed #8199 |
| 13 | 10 (a1 F-009) short REFLEX_SECRET_KEY raw traceback | reflex | new | P3 | filed #8200 |
| 14 | 12 (a1 F-014) /_upload 500 for a part without filename | reflex | new | P3 | filed #8203 |
| 15 | 13 (a1 F-015) rx.upload only in an app wrap, no /_upload | reflex | new | P3 | pending |
| 16 | 14 + 15 ImmutableStateError / SessionAuthorizationError wording | reflex | new | P3 | pending |
| 17 | 16 (F-031) StringVar.title() vs Python | reflex | new | P3 | pending |
| 18 | 26 StringVar.split() with no argument | reflex | new | P3 | pending |
| 19 | 17 (F-030) rx.plotly handlers never attach when map tiles fail | reflex | new | P3 | pending |
| 20 | 18 (F-032) rx.plotly on_relayout passes no data | reflex | comment on #4532 | as is | pending |
| 21 | 19 (F-033) rx.plotly data=Figure|None warns | reflex | new | P3 | pending |
| 22 | 20 (F-034) export --zip-dest-dir packs earlier zips | reflex | new | P3 | pending |
| 23 | 21 (a1 F-010) mixin warning via deprecated console.warn | reflex | new | P3 | pending |
| 24 | 23 (a1 F-018) #7905 compile failure is a raw traceback | reflex | new | P3 | pending |
| 25 | 24 (a1 F-017) makemigrations fix misses 0.11 env.py | reflex | new | P3 | pending |
| 26 | 25 (a1 F-019) components-core sdist build loses upload.pyi | reflex | new | P3 | pending |
| 27 | E1 (F-022) AG Grid no rows on plain-HTTP prod from a LAN host | reflex-enterprise | new | needs label | pending |
| 28 | E2 fastmcp ERROR traceback on anonymous protected read | reflex-enterprise | new | needs label | pending |
| 29 | X1 (F-037) xy[reflex] admits reflex 0.12 with xy < 0.0.10 | xy | comment on #447 | - | skipped (one-time upgrade issue, same reason as 2) |

Dropped: 3 (F-023, fixed by #8170), 22 (fixed by #8167; #7263 is moot), 31's backend-log half (fixed by #8166),
E3 (duplicate of reflex-enterprise #294 and #295), 15 (folded into 14).
