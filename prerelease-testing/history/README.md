# Pre-release campaign history

The narrative record of every pre-release QA pass: what was tested, what was found, how it was triaged. Each directory
keeps the campaign's top-level documents (`README.md`, `FINDINGS.md`, `RELEASE_PLAN.md`, and where they existed
`CAMPAIGN_STATE.md`, `PLAN.md`, `REVIEW.md`, publish-validation notes). The 0.10.0a3–a5 passes also keep every work
item's `NOTES.md` under `notes/<item>.md` (exact rerun commands and per-check observations).

| directory | pass | outcome (details in its RELEASE_PLAN.md) |
|---|---|---|
| `2026-08-27-v0.9.9a1` | reflex 0.9.9a1 pre-release | 29 confirmed findings triaged into fix-before-release vs filed |
| `2026-09-10-v0.9.11a1` | reflex 0.9.11a1 pre-release + published validation | maintainer decisions and PR / issue disposition; final release preflight |
| `2026-09-18-v0.9.12a1` | reflex 0.9.12a1 pre-release | five fix-before-release items fixed and re-verified on 0.9.12a2 + enterprise 0.9.6a1; deferred findings filed |
| `2026-10-05-v0.10.0a1` | 0.10.0a1 exploration (+ enterprise 0.9.7a4) | release gate held on an enterprise logout-recovery security weakness (enterprise #245); see FINDINGS.md / REVIEW.md |
| `2026-10-06-v0.10.0a1-gaps` | 0.10.0a1 gap validation | FINDING-001… (later referred to as F-0xx); F-001…F-006 fixed in a2 |
| `2026-10-07-v0.10.0a2` | a2 re-verification + new findings | N-0xx; N-025 / N-032 / N-004 / N-005 / N-039 / N-008 fixed or decided for a3 |
| `2026-10-07-v0.10.0a3` | a3 re-verification (+ enterprise 0.9.7a5) | A3-11 / A3-12 storms fixed by #7505; class-default assignment layer backed out by #7516 |
| `2026-10-08-v0.10.0a4` | a4 re-verification + spot check | nothing new blocking; A4-01 / A4-02 / A4-03 low |
| `2026-10-08-v0.10.0a5` | final pre-release pass for 0.10.0 | every fixed regression re-verified; A5-01 shipped in 0.10.0 as a documented breaking change |
| `2026-10-23-v0.10.1a1` | 0.10.1a1 pass (+ enterprise 0.9.8), eight explorers + verifiers | R101-NN findings; R101-01 (stale views after an AG Grid edit) fixed in rxe 0.9.10; not folded into `../REGISTRY.md` |
| `2026-10-26-v0.10.1a2` | 0.10.1a2 validation of the sibling floors | GO for 0.10.1 with rxe 0.9.10 |
| `2026-12-04-v0.12.0a1` | 0.12.0a1 exploration: sessions, streams, background state, forms/uploads, enterprise, upgrade (+ guide review) | FINDING-001…019; plain-HTTP sessions and rxe AG Grid fixed for a2 |
| `2026-12-08-v0.12.0a2` | a2 re-verification + eight gap clusters + Safari/Firefox | FINDING-020…040; no release at a2 (020, 021 HIGH; 023 decided blocking); post-release issue drafts |
| `2026-12-08-v0.12.0a3` | a3 release gate: sessions, replicas, proxies with real nginx and Caddy | 020/021/023 fixed; FINDING-041 (Host-rewriting proxy) blocked the final; 042…047 low |
| `2026-12-08-v0.12.0a4` | a4 re-gate, HTML/URL adversarial probe, 0.11 → 0.12 upgrade-path probe, Safari/Firefox | 041 fixed; a4 fit for final; U-1 packaging decision |
| `2026-12-09-v0.12.0-adversarial` | adversarial probes on a4: uploads/state/events and sessions/proxies | A/B/C and clock skew fixed before the final; docs items |
| `2026-12-09-v0.12.0a5` | final verification of a5 | ship; N1 (Codespaces `--env dev`) documented |
| `2026-12-10-v0.12.0` | smoke of the published finals + the cycle summary | pass; docs deploy pending for the guide link |
| `2026-12-16-v0.12.1` | 0.12.1a1 exploration (12 clusters + verifiers, 2 lower-impact validators), a2 re-verification, final stock-install smoke | FINDING-001…022; 001…011 fixed in a2 (006 in sonner 0.10.2a2), 014 mitigated by a warning (#8339, redesign #8340); 0.12.1 shipped 2026-12-17 |

Paths inside these documents (`a3_hydration/src/...`, `reverify_core/...`, `logs/...`, `shots/...`) refer to each
campaign's original layout. The reusable inputs among them were consolidated into `../fixtures/` (each fixture README
says where a fixture came from); the full original trees — logs, screenshots, frame dumps, results and every
intermediate fixture copy, about 320 MB — are preserved on branch `claude/reflex-prerelease-testing-t0sd90` at commit
`008ce80ef546c40ae574d641f425094afc632a6f`, under `prerelease-testing/` (0.9.x passes) and `prerelease_testing/`
(0.10.0 passes, directories `2026-10-05`, `2026-10-06`, `2026-10-07`, `2026-10-07-a3`, `2026-10-08-a4`,
`2026-10-08-a5`). Read one with `git show 008ce80ef:<path>`.

The 0.10.1 and 0.12.0 passes keep their item notes under `notes/<item>.md` and per-cluster reports under `reports/`.
Paths inside them (`drivers/...`, `out/...`, `evidence/...`) refer to the run directory, which is preserved on this
branch: the 0.10.1 runs at commit `70a69e60ed27` and every 0.12.0 run at commit `d8652f871`, under
`prerelease-testing/runs/<dir>/`. Read one with `git show d8652f871:prerelease-testing/runs/<dir>/<path>`, or check the
whole tree out with `git worktree add /tmp/qa-0.12 d8652f871`. Issues filed from the 0.12 passes link the a1/a2 runs at
`70a69e60ed27`.

The 0.12.1 run tree (apps, drivers, probes, trimmed evidence) is preserved at commit `82adb1b12` under
`prerelease-testing/runs/2026-12-16-v0.12.1a1/`. `2026-12-16-v0.12.1/notes/` keeps each cluster's `NOTES.md` and the a2
re-verification groups' `NOTES.md` and `RESULTS.md`; `reports/` keeps the per-cluster reports.

The deduplicated status of every finding across all passes is in `../REGISTRY.md` (the 0.12.0 cycle is its section 10, the 0.12.1 cycle its section 11).
