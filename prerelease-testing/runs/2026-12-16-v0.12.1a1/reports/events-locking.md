# events-locking (Fable medium) — all 7 changes pass dev+memory and prod+Redis; STATE-46/47, EVT-06, EVT-02 fixed.
- E1 (low, regression, documented by #8078): keyword-partial `h(c="C")` with defaulted earlier params: trigger arg moves from b to a.
- E2 (low, regression): prod+Redis, task never leaving `async with self` (not awaited) blocks the tab until reload; 0.12.0 recovered after 10 s lock expiry. No warning logged.
- E3 (low, pre-existing): rx.memo prop typed EventHandler[pointer_event_spec] delivers nulls (spec applied twice).
- E4 (low, pre-existing): client_error with extra positional args → TypeError traceback.
- anomaly: #8234 message says "bytes" on websocket where unit is characters.
