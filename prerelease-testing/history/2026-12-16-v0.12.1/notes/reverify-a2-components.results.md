# components: re-verification results on reflex 0.12.1a2 (PyPI, 2026-12-17)

Versions: a2 = reflex/base 0.12.1a2, radix 0.12.1a2, sonner **0.10.2a1** (sonner was not re-released). a1 = the 0.12.1a1 train (control). prev = 0.12.0.
Details and rerun commands are in `NOTES.md`. Paths below are relative to this directory.

| finding | original repro | a1 (control) | a2 result | verdict | evidence path |
|---|---|---|---|---|---|
| FINDING-004 (#8328): untyped submitter inside `rx.dialog.close` / `rx.alert_dialog.action` stops submitting | `dlgapp` I2/Q/Q2/+Enter (`components/NOTES.md` §1) and `vcapp` A/B/E/G (`components/verify`), clicked and by Enter | Reproduces. 13/13 regression cases give `-/closed` (on_click runs, on_submit does not) in dev, both motions | Submits again and closes in all 13 cases (`on_click` → `on_submit`, payload identical to 0.12.0), by click and Enter, dev and prod, default and reduced motion. One dev `console.warn` DeprecationWarning (exact text checked) fires only on a submission that went through: 13/13 untyped submits, 0 on typed, invalid, direct-child or `type="button"` cases. It fires once per page load (2 warnings over 2 loads × 4 submits). Prod: 0 warnings, and the branch is stripped from the bundle. Reviewer case (empty `required` input, untyped Cancel, with `on_click` or nested): closes, no submit, no warning, same as 0.12.0. `type="submit"` on an invalid form stays open with "Please fill out this field."; `type="button"` only closes | **FIXED** | `out/dlg-table.md`, `out/dlg-a2-{dev,prod}-{no-preference,reduce}.json`, `out/dlg-a2-{dev,prod}-once.json`, `out/dlg-a1-dev-*.json`, `out/dlg-prev-dev-*.json`, `out/dialog-a2-dev-vc.json` |
| FINDING-006 (#8326): inline `rx.toast.provider` loses Radix theme tokens | `vcapp` `QA_TOASTER=inline` (indigo and grass), `toastapp` `TOAST_INLINE=1 TOAST_RADIX=1` | Reproduces: toast bg `rgba(0, 0, 0, 0)` while the `rx.color("accent",3)` probe shows `rgb(230, 244, 254)` | Unchanged from a1. Toast bg `rgba(0, 0, 0, 0)` in light, dark and grass; text inherits black/white; no `reflex-toast-portal` element and no `<template>` anchor; the section's parent is `BODY`. The fix is merged (in the `v0.12.1a2` tag) but **reflex-components-sonner was not re-released**: PyPI stops at 0.10.2a1, and the installed `toast.py` has no `reflex-toast-portal` | **NOT FIXED** (fix not shipped) | `out/toast-a2-dev-inline-{indigo,grass}.json`, `out/toast-a1-dev-inline-indigo.json`, `out/toast-table-a2.txt`, `shots/toast-a2-dev-inline-indigo-light.png`, `shots/toast-a2-dev-inline-grass-light.png`, `shots/toast-a2-inline1-light-mode.png` |
| CMP-31: prod badge swallowing `#portal` | gridapp prod, double-click the image cell | still fixed (a1 pass) | Badge ×2 in the SSR HTML, `#portal` present, 1 root theme, sonner section under BODY, overlay `1 of 2` with 4 `<img>` | FIXED (still) | `out/grid-a2-prod.json`, `shots/grid-a2-prod-img-overlay.png` |
| CMP-11: moment locale leak | gridapp `/moment` | still fixed (a1 pass) | plain/plain2/english `Thursday 14 March 2024`, french `jeudi 14 mars 2024`, in dev and prod | FIXED (still) | `out/grid-a2-{dev,prod}.json` |
| Smoke: #8233 typed submit and reduced motion | dlgapp typed cases | pass | Identical to a1 (and 0.12.0 default motion), in reduce too; no "form is not connected" warning | no regression | `out/dlg-table.md` |
| Smoke: #8175 color mode | cmapp, 9 steps | pass | All 9 steps identical to a1 | no regression | `out/cm-a2-dev.json` |
| Smoke: #8249 / #8279 sonner (same-id title, Var message, fallback alert, toast over dialog) | toastapp inline1 | pass | All 25 steps identical to a1; alerts `['var message 2','FT']` | no regression | `out/toast-a2-inline1.json`, `out/toast-table-a2.txt` |
| Smoke: #8040 / #8059 dataeditor, #8253 plotly | gridapp dev and prod | pass | Every key equals the a1 JSON (borders, dropdown copy `['0','false','','a','1','true']`, edit round trip, plotly None↔figure); 0 "Passing None" warnings | no regression | `out/grid-a2-{dev,prod}.json`, `out/grid-a2-dev-edit4.txt` |

## New problems

### N-1: the FINDING-006 fix (#8326) is not in any published package (release process; blocks closing FINDING-006)
- **Repro:**
  - `curl -s https://pypi.org/pypi/reflex-components-sonner/json` lists releases up to `0.10.2a1` only.
  - `git merge-base --is-ancestor b0788b5a1 v0.12.1a2` succeeds.
  - `git show v0.12.1a2:packages/reflex-components-sonner/src/reflex_components_sonner/toast.py | grep -c reflex-toast-portal` gives 1, while the installed `$SB/envs/a2/.../reflex_components_sonner/toast.py` gives 0.
- **Consequences:**
  - The theme-mirroring code has not been exercised in any alpha. If sonner 0.10.2 final is built from the train branch, the code ships untested.
  - The `v0.10.2a1` section of the sonner CHANGELOG at the a2 tag was hand-edited to describe behaviour that the published `0.10.2a1` wheel does not have.
- **Likely cause (inferred):** #8326 edited a news fragment that the a1 materialization had already consumed on the train branch, so `packages/reflex-components-sonner/news/` at `v0.12.1a2` has only `.gitkeep` and the continued pre-release did not select sonner.
- **Suggested action:** cut `reflex-components-sonner 0.10.2a2` and re-run this check before the final.
- **0.12.0:** not applicable; 0.12.0 never had the portal, and its inline toasts kept the tokens.

### N-2 (low, alpha-only): `pip install -U --pre reflex` from an existing a1 environment keeps radix 0.12.1a1, so the FINDING-004 fix is not delivered
- **Cause:** `reflex 0.12.1a2` requires `reflex-components-radix>=0.12.1a1`.
- **Repro (stock pip):**
  - `pip install --pre reflex==0.12.1a1 reflex-components-radix==0.12.1a1`
  - then `pip install -U --pre reflex` gives reflex 0.12.1a2, base 0.12.1a2, **radix 0.12.1a1** (the installed `base.py` has no `reflexWarnedUntypedSubmit`).
- **Not affected:** `uv pip install -U` upgrades radix to 0.12.1a2, and a fresh install resolves radix 0.12.1a2.
- **0.12.0:** not applicable. This is the same mechanism as FINDING-002, at alpha granularity.
- **For the final:** `reflex` must floor radix at a version that contains #8328 (`>=0.12.1`), and sonner at one that contains #8326.

No new behavioural regressions were found: every case in the 58-case dialog matrix, and every smoke check, matches a1 or 0.12.0.
