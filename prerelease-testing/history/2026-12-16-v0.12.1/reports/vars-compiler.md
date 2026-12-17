# vars-compiler (Opus medium) — 707/707 string-op cases match Python (prev 104 diffs); #7882 no false positives in 16 valid sets (case-only conflict now errors; prev silently lost a page on macOS); #8285 byte-identical across hash seeds; #7630 no false positives; typing improved (pyright 7→2, mypy 14→3). STATE-05/11..19 fixed.
- V1 (low, documented regression): StringVar.replace with JS regex Var no longer expands $1/$& — no escape hatch; worth a migration sentence in notes.
- V2 (low, pre-existing): rx.memo param named `key` renders empty; #8284 message steers toward memo pattern.
- V3 (low, pre-existing): enable_state=False error text says "at least one subclass must be defined" even when one is.
