# reflex 0.12.0 final: published-package smoke test (2026-12-10, 16:10-16:45 UTC)

Read-only. Everything installed from PyPI with stock pip 26.3.1 on Python 3.13 (no `--pre`), driven in Chromium.
Raw outputs are in `out/`, the scripts in `harness/`.

## Result

PASS on every package, install and app check. One item is pending: the upgrade guide link in the Discord draft
doesn't resolve yet, because reflex.dev hasn't been redeployed since the guide merged.

| Check | Result |
|---|---|
| PyPI: 21/21 train packages at tag v0.12.0 (`out/versions.txt`) | PASS. The 16 released in the three waves are each PyPI's latest version, with a wheel and an sdist, none yanked |
| .pyi audit (`out/pyi.txt`) | PASS: 122 stubs in wheel and sdist, no foreign stubs |
| Wheels match the tags (`out/sources.txt`) | PASS: a5..final and core a2..final diffs identical; all 28 frontend files in reflex-base match v0.12.0 |
| Git tags | PASS: 16 tags, all on main (wave 1 57579aa04, core b4084463c, reflex 26ceb7439) |
| GitHub releases | PASS: 16 releases, none draft or prerelease; v0.12.0 is marked latest and has SHA256SUMS attached |
| `pip install reflex==0.12.0`, `pip install reflex`, `pip install 'reflex[db]==0.12.0'` | PASS: all finals, no pre-release anywhere in the freeze, `pip check` clean. reflex's sibling floors are all finals (`out/reflex-requires.txt`) |
| `reflex init --template blank` + counter app, `reflex run` dev | 9/9 |
| `reflex run --env prod` (single port) | 9/9 |
| `reflex export`, static frontend + `--backend-only` | 9/9 with `REFLEX_DEPLOY_URL` set to the frontend origin. Without it the websocket gets a 403 with a clear warning. 0.11.0 does the same (verified, 3/9 on 0.11 too), and the sessions guide documents it, so it's not a regression |
| `pip install -U reflex` from a 0.11 env (built with `--uploaded-prior-to 2026-12-03`) | PASS: every reflex package moves to its final, `pip check` clean. The same app directory, with its 0.11 `.web`, runs 9/9 in dev and prod |
| `pip install -U reflex` from a real a5 env (built with `--uploaded-prior-to 2026-12-10T00:00Z`: core a2, leaves a1) | PASS: everything moves to finals, no alphas left. The app runs 9/9 in dev and prod |
| `reflex==0.11.0` installed today (U-1: radix 0.12.0, markdown 0.12.0 and plotly 0.11.0 on reflex-base 0.11.0) | `pip check` clean, prod 9/9 |
| xy 0.0.10 + reflex-enterprise 0.9.15 + reflex 0.12.0 in one venv | `pip check` clean. xy prod 8/8, with chart pixel hashes identical to a5. rxe AG Grid dev 7/7 |
| Discord changelog link (github.com/reflex-dev/reflex/releases/tag/v0.12.0) | 200 |
| Discord upgrade guide link (reflex.dev/docs/changelog/upgrading/upgrading-to-0-12/) | **Not live.** The fetch returns a client error. The live changelog page still tops out at v0.11.0, and its sidebar lists only "Upgrading to 0.11" and "Upgrading to 0.10". The guide is on main (`docs/changelog/upgrading/upgrading-to-0-12.md`), so it needs a docs deploy before the post. reflex.dev is blocked from this sandbox, so this was checked with the fetch tool rather than curl |

Each 9/9 run does the following: render, 3 clicks reach 3, reload keeps 3, a click after the reload reaches 4, client
navigation and a direct load of /other show 4, and a second browser context starts at 0 and stays isolated. Every run had
zero page errors, zero 4xx/5xx responses and zero console errors or warnings.

## Notes

- One `pip install 'reflex[db]==0.12.0'` about 8 minutes after upload got a stale PyPI index without 0.12.0. A retry
  a minute later worked. This was PyPI CDN lag, with nothing to fix.
- The xy and rxe demo apps log the same deprecation warnings as on a5 (implicit Radix Themes enablement, plus
  `rx.Model` and `ArrayVar.foreach` in the rxe demo). xy shows the same single 404 console line as on a5.
