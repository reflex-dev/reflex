---
name: tune-ci
description: Reduce CI cost and feedback latency by measuring runner spend, queue delays, job duplication, caches, test selection, and fleet sizing. Use for pipeline efficiency; route broken main or release-validation checks to garden-ci.
disable-model-invocation: false
license: MIT
metadata:
  source: "https://github.com/vincentkoc/vstack"
---

# CI Tune

Reference write-up and technical appendix: [OpenClaw CI Cost Reduction](https://vincent.build/openclaw-ci-cost-reduction/).

## Purpose

Reduce CI cost and shorten feedback while keeping required checks.
Use the [technique guide](references/article-guide.md) to find all seven
techniques, measurement methods, and reference patterns.
Verify the target repository's current workflows before applying them.

## When to use

Use `tune-flaky-tests` to improve how existing tests detect regressions.
Use `tune-ci` for a CI baseline, a cost or latency regression, an optimization patch, or a
campaign across repositories or runner pools. Choose audit or implementation
from the request. An audit ends with evidence and ranked opportunities.
Implementation adds scoped changes, proof, and a rollback path. Follow the
repository's own review and rollout rules.

## Inputs

- Repositories, workflows, triggers, or runner pools in scope and what success means.
- Current workflow and ruleset definitions, exact revisions, run attempts,
  step timing, and usage or billing data where available.
- Required PR, main, scheduled, platform, security, and release checks and the
  behavior each protects.

## Workflow

1. **Baseline the wait and the work.** Map the path from change to required
   result. Measure queue, setup, execution, and the final dependency chain.
   Record runner time, cost basis, useful results, and failure or retry counts
   for comparable cohorts. Use the [measurement guide](references/measurement.md)
   for fleet attribution, matched replays, and reporting claims.
2. **Rank demonstrated waste.** Inspect the largest cost or latency drivers.
   Before deleting a test or assertion, name the regression and identify the
   retained test that would catch it. Prove that with a deliberate regression
   where practical. Fix slow failures at the fixture, process, or service
   boundary that causes them. Keep independent platform and integration proof.
3. **Run each check when its result is needed.** Keep required PR results and
   immediate main guards. Move genuinely deferrable work only when a scheduled
   or release owner can qualify a named revision, surface failures, and act on
   them. Cancel superseded work within its own lane and make eligible skip
   decisions before runner allocation. Check the required status on both
   selected and skipped paths. A required status passes only with confirmed
   no-work or passing applicable checks. On classifier error, run broader
   checks or fail according to repository policy. Deduplicate automated
   reviews by revision and request fresh review when the patch warrants it.
4. **Select affected work conservatively.** Use the exact diff, test owners and
   dependencies to plan existing jobs. Retain fixed checks, run changed tests
   and broaden on unknown inputs. Read the [adaptive testing guide](references/adaptive-testing.md)
   before changing selection, recorded dependencies, or test omission policy.
5. **Reduce the cost of the remaining work.** Bring cheap, deterministic
   feedback closer to the author and keep required CI checks. Profile setup
   before changing compilers, checkouts, caches, artifacts, worker isolation,
   sharding, or runner classes. Pack compatible work, balance by time and size
   from measured resource use. Use the [fleet examples](references/fleet-patterns.md)
   to choose a representative proof and avoid repeating failed approaches.
6. **Verify and close.** Re-run equivalent workloads on the candidate, exercise
   failure and fallback paths, and report cost and waiting time together. Name
   settings or source to revert, who watches for regressions after rollout, and
   what remains unmeasured. If the evidence cannot support a safe improvement,
   state the gap and what would resolve it.

## Outputs

Return the baseline, the largest avoidable costs, what protects required
behavior, and the next change ranked by expected benefit, risk, and evidence.
For applied changes, include revisions or PRs, exact run attempts, retained
checks, before and after measurements, and any unverified rollout assumptions.

Use the [results template](references/measurement.md#results-template) when reporting before-and-after outcomes.

## Flow

```mermaid
stateDiagram-v2
    [*] --> Baseline
    Baseline --> Blocker: Evidence unavailable
    Baseline --> RankCandidates: Comparable evidence
    RankCandidates --> Report: Audit or no supported change
    RankCandidates --> VerifyChange: Implementation in scope
    VerifyChange --> Blocker: Proof or fallback fails
    VerifyChange --> Report: Required proof passes
    Blocker --> Report
    Report --> [*]
```
