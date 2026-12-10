# Release train runbook (lessons from 0.12.0)

How the 0.12.0 train actually moved from the first alpha to the finals, and the traps it hit. The pipeline itself is
documented in `packages/reflex-release/README.md` on `main` ("Cutting a release", "Dependency pins across a release",
"Troubleshooting"); this file is the practical layer on top: what to run in which order, and what went wrong. The QA
side of each step is in [`README.md`](./README.md) and the `prerelease-test` skill.

## Timeline of 0.12.0

| date (UTC) | step | what shipped |
|---|---|---|
| 12-04 | `new-prerelease-minor` cut the train `r/pre-2026.12.04-47424220534` | a1: reflex, reflex-base, reflex-components-core, -radix 0.12.0a1; plotly 0.11.0a1; the other leaves patch a1s (21 packages) |
| 12-07 | `main` merged into the train (aee327713) | — |
| 12-08 | `continued-prerelease` (no boxes) | a2: reflex + reflex-base |
| 12-08 | main squashes cherry-picked onto the train (`-x`), then `continued-prerelease` | a3: reflex + reflex-base |
| 12-08 | cherry-picks for the FINDING-041 fix and every main fix since a3 except one unrelated package's PR; dispatch with boxes ticked | a4: reflex/base 0.12.0a4, core 0.12.0a2, markdown 0.10.1a2 |
| 12-09 | markdown moved to the 0.12 minor by a seeded changelog heading (b8ba5b173) | markdown 0.12.0a1 |
| 12-09 | cherry-picks of the pre-final fixes; dispatch ticking reflex + reflex-base | a5: reflex + reflex-base |
| 12-10 | `release-from-prerelease`, wave 1 (PR #8231, squash-merged as 57579aa04) | reflex-base 0.12.0 + 11 leaf components + reflex-docgen + reflex-release (14) |
| 12-10 | wave 2, dispatched from `main` (#8239) | reflex-components-core 0.12.0 |
| 12-10 | wave 3, dispatched from `main` (#8240) | reflex 0.12.0 |

Every wave is: the dispatch opens a PR, the PR merges, `release_from_changelog` builds, the `pypi` environment is
approved, the tags and GitHub releases appear. Only then dispatch the next wave.

## Moving work onto the train

- Fixes land on `main` first (one PR per finding, regression test first), then reach the train. Two ways were used:
  - merge `main` into the `r/pre-*` branch (what the reflex-release README describes; done once, 12-07), or
  - cherry-pick the squash commits with `git cherry-pick -x` (12-08 onward), which lets you leave a PR out. Check
    that the touched files end up identical to `main` (`git diff <main-sha> HEAD -- <files>`).
- `r/pre-*` branches have no branch rules; maintainers push to them directly.
- A PR that edits a news fragment the train already consumed into its CHANGELOG (on the train the fragment is gone)
  conflicts as modify/delete. Apply its wording to the CHANGELOG entry on the train instead (#8194 did this to two
  reflex-base entries).
- PRs that only touch packages outside the train (reflex-build-sdk, reflex-hosting-cli) can stay off the train; they
  release from `main` on their own.

## Dispatching prereleases

- `continued-prerelease` runs **on** the train branch. With no boxes ticked it auto-selects every package with
  pending fragments. In 0.12 that selection pulled in **reflex-otel**, whose changelog tops at a final (0.2.1), and the
  dispatch failed ("continued-prerelease needs an alpha-topped changelog"). Tick the packages explicitly (a3, a5:
  reflex + reflex-base; a4: reflex, reflex-base, reflex-components-core, reflex-components-markdown).
- Dry-run locally first: `uv run reflex-release plan --action continued-prerelease [--packages a,b]` on the train.
- A package that must jump to a new minor mid-train (markdown, for #8185's breaking change): seed
  `## v0.12.0a1 (<date>)` / "No significant changes." at the top of its CHANGELOG on the train (the README's
  hand-seeded-heading path), raise the floors that depend on it, push straight to the branch, approve the publish.
  Until that tag exists the workspace builds the package as `<old patch>aN.devM`, below the new floor: `uv sync` still
  works, `uv pip check` complains.
- With `strict = true` dynamic versioning (#8176) a shallow clone builds reflex as `0.11.0.dev0`. Unshallow before
  `uv sync` or a local `reflex-release plan`.
- Pre-release floors only lift to what's needed: `pip install -U reflex==<aN>` from an older alpha env keeps
  components at the older alpha when the floor allows it. That is expected during the train; wave 3 lifts the floors
  to the finals.

## Releasing the finals

1. **Plan the waves.** `uv run reflex-release plan --action release-from-prerelease` on the train (and again after
   every change). For 0.12 it showed three waves, because each package's final can only publish once its sibling
   floors can be met by finals:
   1. reflex-base, the leaf components, reflex-docgen, reflex-release (auto-selected with no boxes ticked),
   2. reflex-components-core (its `reflex-base >= 0.12.0a1` needs base final),
   3. reflex (its component floors lift to the finals; it publishes last).
   Leave reflex-otel out (see below).
2. **Decide irreversible packaging questions before wave 1.** Once the leaf finals are on PyPI they are what every
   unpinned or loosely pinned older app resolves. For 0.12 that meant a pinned `reflex==0.11.0` app picks up markdown
   0.12 (sanitizer), plotly 0.11 (Plotly.js 4), gridjs 0.10.1 and radix 0.12 on its next fresh install (registry
   PKG-17). Raising the leaves' `reflex-base` floor to the new minor before wave 1 is the only option that protects users
   who do nothing; 0.12 shipped without it.
3. **Wave 1 PR.** If `main` moved since the train branched, the PR conflicts. Merging `origin/main` into the PR branch
   re-adds every news fragment `main` gained after the train's last `main` merge, including the ones the train's
   alphas already consumed. Delete those fragments in the merge commit so `news/` matches the train, or they release a
   second time (29 fragments plus two modify/delete conflicts for 0.12). Keep the train's side of files the train
   changed on purpose (the upgrade guide text).
4. **After wave 1 squash-merges, the train is finished.** The squash commit makes the train a non-ancestor of `main`,
   and planning from the train fails with `tag reflex-base-v0.12.0 already exists`. Dispatch waves 2 and 3
   (`release-from-prerelease`, no boxes) **from `main`**. Check that `main`'s root/core/base `news/` is empty first, so
   nothing releases twice. Any stray `## vX.Y.ZaN` headings left on the train from a cancelled publish run don't matter
   once you move to `main`.
5. **Approve each publish and wait for its tags** before the next dispatch. `pip` may not see a new upload for a few
   minutes (CDN); that is not a failed release.
6. **Post-release smoke** (`fixtures/release_smoke/`): stock pip with no `--pre` (`reflex==X`, `reflex`, `reflex[db]`),
   `pip install -U reflex` from the previous final and from the last alpha (rebuilt with `--uploaded-prior-to`),
   `reflex==<previous final>` today, init / dev / prod / export in Chromium, reflex-enterprise and xy on the new reflex,
   `.pyi` audit, wheels against the tags, tags and GitHub releases (the root package marked Latest).
7. **Docs and announcement.** The upgrade guide link (`reflex.dev/docs/changelog/upgrading/upgrading-to-0-12/`) only
   resolves after reflex.dev is redeployed from `main`; at 0.12.0 release time it still showed v0.11.0. Deploy the docs
   before posting the announcement, and check both links (GitHub release, upgrade guide) return 200.

## Packages outside the train

- **reflex-otel** had 5 fragments (one breaking) that 0.12 did not release: its changelog tops at a final, so
  `continued-prerelease` can't take it, and its floor `reflex-base >= 0.11.1.dev0, != 0.12.0a1` held it back from a2.
  Plan: `release-minor` from `main` now that reflex-base 0.12.0 is final. Before that, fix the
  `+reflex-logger-otlp-bridge.feature.md` sentence "needs reflex-base 0.11.1 or later" (should name 0.12.0). Its tags
  are not ancestors of `main`, so a local build reports 0.0.1.devN.
- reflex-build-sdk and reflex-hosting-cli released from `main` during the train (0.1.7 / 0.2.7). A stock install of a
  reflex alpha picked them up; they are not train packages.
- reflex-enterprise and xy are separate repositories; check that their latest releases work on the new reflex before the
  final (0.12.0 needed rxe 0.9.15 and xy 0.0.10) and say which versions are required in the upgrade guide.

## The upgrade guide

- Write it as a PR during the train and keep it aligned with every alpha. In 0.12 it was retargeted from `main` to the
  train (rebased onto the train tip), merged there, and reached `main` with wave 1.
- Every breaking fragment added after a1 needs its own guide entry. Keep a list as the train moves (a4 added #8180,
  #8182, #8183, #8185; a5 added the #8214 Codespaces note and #8209 worker-thread writes).

## Known CI noise on `main` during 0.12

Not caused by the train; don't chase them when gating a release:

- `reflex-docs-macos`: intermittent prerender timeout (`Prerender: Request failed for /docs/`).
- unit tests: timing-sensitive `tests/units/reflex_workflow/engine/test_runner.py` cases on Postgres,
  `test_redis_token_manager_enumerate_tokens` (`3 == 2`, Redis "attached to a different loop"),
  `test_blocking_just_over_threshold_is_detected` on macOS, and a `shutil.Error` race in
  `tests/units/reflex_release/test_cli.py` copying a `.git/objects/maintenance.lock`.
- The docs browser tests (`reflex-docs (3.12)`) run only on push to `main`, never on PRs; a docs app pinned to an old xy
  broke them for a week before 0.12 (xy < 0.0.10 rejects session-bound client tokens).
- Locally, `tests/units/reflex_bench/drivers/test_browser.py` fails in the cloud sandbox (its Playwright pin wants a
  Chromium build `/opt/pw-browsers` lacks); unrelated to the code.

## Open after 0.12.0

- reflex-otel minor release (above).
- `reflex run --env dev` in a GitHub Codespace never connects since #8214 (registry SESS-21): documented with a
  `REFLEX_API_URL` workaround, code fix deferred. #8214's own "check in a real Codespace" box was never ticked (SESS-20).
- The post-release issue queue: `history/2026-12-08-v0.12.0a2/issue-drafts/QUEUE.md` lists the drafts still pending
  (items 15-28); the a3 and probe follow-ups are in `REGISTRY.md` section 10 as **open — not filed**.
