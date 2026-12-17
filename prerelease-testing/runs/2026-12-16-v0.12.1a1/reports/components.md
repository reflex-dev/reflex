# components (Opus high) — explorer report summary
- PASS: #8233 typed-submit fixes (reduced motion, validation keeps dialog open), #8175 (no visible/compile change), #8249, #8279 z-order, #8040, #8059, #8253. CMP-31, CMP-11 fixed.
- ISSUE C1 (medium, REGRESSION): untyped Save with on_click (or nested in hstack) inside rx.dialog.close/alert_dialog.action no longer submits; Enter in the input too. Trigger wraps on_click child in rx.flex so type=button lands on flex; submitFormBeforeClose cancels native submit of untyped submitter. Changelog's break description inaccurate (direct untyped child never submitted on 0.12.0).
- ISSUE C2 (medium, REGRESSION): inline rx.toast.provider portaled to <body> loses Radix theme tokens; rx.color accent/gray toast styles render transparent.
- anomaly: data_editor keyboard edit sequence flaky on both versions (not regression).
Verifier: "Verify 0.12.1a1: components findings" (ports 3800/8800).
